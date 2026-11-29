"""End-to-end FastAPI API and Typer CLI integration tests."""

from __future__ import annotations

import inspect
import json
from pathlib import Path
from typing import Dict

import pytest
import yaml
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from archsynth.cli.app import app as cli_app

pytestmark = pytest.mark.integration


def test_full_api_workflow(
    client: TestClient,
    admin_headers: Dict[str, str],
    architect_headers: Dict[str, str],
    tmp_path: Path,
) -> None:
    # Health probes & plugin catalog
    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").status_code == 200
    plugins_resp = client.get("/api/v1/plugins")
    assert plugins_resp.status_code == 200
    assert "nvidia_auto_ontology" in [p["name"] for p in plugins_resp.json()["ontology"]]
    assert client.get("/api/v1/plugins/ontology/nvidia_auto_ontology").status_code == 200

    # Auth /me, admin users & audit log
    me = client.get("/api/v1/auth/me", headers=architect_headers)
    assert me.status_code == 200
    users = client.get("/api/v1/auth/users", headers=admin_headers)
    assert users.status_code == 200
    assert client.get("/api/v1/auth/audit", headers=admin_headers).status_code == 200
    arch_id = me.json()["id"]
    role_upd = client.patch(
        f"/api/v1/auth/users/{arch_id}/role",
        headers=admin_headers,
        json={"role": "architect"},
    )
    assert role_upd.status_code == 200

    # Create project configured for CALM + YAML + NVIDIA Auto Ontology
    create_resp = client.post(
        "/api/v1/projects",
        headers=architect_headers,
        json={
            "name": "Core Banking",
            "description": "Banking architecture",
            "config": {
                "output_target": "calm",
                "output_format": "yaml",
                "llm_provider": "mock",
                "llm_config": {"api_key": "super-secret-llm-key"},
                "ontology_engine": "nvidia_auto_ontology",
                "eval_engine": "nvidia_auto_ontology_eval",
            },
        },
    )
    assert create_resp.status_code == 201
    project = create_resp.json()
    project_id = project["id"]
    assert project["config"]["llm_config"]["api_key"] == "***REDACTED***"

    # Update project preserving masked secret
    upd = client.patch(
        f"/api/v1/projects/{project_id}",
        headers=architect_headers,
        json={"description": "Updated banking", "config": project["config"]},
    )
    assert upd.status_code == 200

    # Attach local folder + upload markdown & SVG diagram + send chat
    sample_dir = tmp_path / "repo"
    sample_dir.mkdir()
    (sample_dir / "main.py").write_text(
        "import psycopg\n@app.get('/accounts')\ndef get_acc(): pass\n", encoding="utf-8"
    )

    src_resp = client.post(
        f"/api/v1/projects/{project_id}/sources",
        headers=architect_headers,
        json={"plugin_name": "local_folder", "label": "Core Repo", "config": {"path": str(sample_dir)}},
    )
    assert src_resp.status_code == 201
    src_id = src_resp.json()["id"]

    # Update attached source label & config via PATCH
    src_upd = client.patch(
        f"/api/v1/projects/{project_id}/sources/{src_id}",
        headers=architect_headers,
        json={"label": "Core Repo Updated", "config": {"path": str(sample_dir), "max_files": 250}},
    )
    assert src_upd.status_code == 200
    assert src_upd.json()["label"] == "Core Repo Updated"
    assert src_upd.json()["config"]["max_files"] == 250

    upload_resp = client.post(
        f"/api/v1/projects/{project_id}/sources/upload",
        headers=architect_headers,
        files={
            "file": (
                "design.md",
                b"**Ledger**: Immutable accounting log\nCustomer calls Core API",
                "text/markdown",
            )
        },
        data={"caption": "Architecture spec"},
    )
    assert upload_resp.status_code == 201

    chat_resp = client.post(
        f"/api/v1/projects/{project_id}/chat",
        headers=architect_headers,
        json={"content": "Core API persists in Postgres Database governed by RBAC and TLS"},
    )
    assert chat_resp.status_code == 201
    assert len(client.get(f"/api/v1/projects/{project_id}/chat", headers=architect_headers).json()) == 2

    # Ontology Discover -> Validate -> Query -> Learn -> NVIDIA readiness
    ont_resp = client.post(
        f"/api/v1/projects/{project_id}/ontology/build", headers=architect_headers, json={}
    )
    assert ont_resp.status_code == 200
    ont = ont_resp.json()
    assert len(ont["entities"]) >= 3

    val_resp = client.get(f"/api/v1/projects/{project_id}/ontology/validate", headers=architect_headers)
    assert val_resp.json()["is_valid"] is True

    q_resp = client.post(
        f"/api/v1/projects/{project_id}/ontology/query",
        headers=architect_headers,
        json={"question": "Postgres Database"},
    )
    assert q_resp.json()["answerable"] is True

    first_entity = ont["entities"][0]["id"]
    cert_resp = client.post(
        f"/api/v1/projects/{project_id}/ontology/entities/{first_entity}/certify",
        headers=architect_headers,
        json={"certified": True},
    )
    assert cert_resp.status_code == 200

    batch_ids = [e["id"] for e in ont["entities"][:3]]
    batch_cert = client.post(
        f"/api/v1/projects/{project_id}/ontology/entities/certify-batch",
        headers=architect_headers,
        json={"entity_ids": batch_ids, "certified": True},
    )
    assert batch_cert.status_code == 200
    assert all(e["certified"] for e in batch_cert.json()["entities"] if e["id"] in set(batch_ids))

    term_resp = client.post(
        f"/api/v1/projects/{project_id}/ontology/terms",
        headers=architect_headers,
        json={"term": "Core Account", "definition": "Primary customer ledger account", "certified": True},
    )
    assert term_resp.status_code == 200

    nv_ready = client.get(
        f"/api/v1/projects/{project_id}/ontology/nvidia/readiness", headers=architect_headers
    )
    assert nv_ready.status_code == 200

    # Evals (Dual-arm, Retrieval, Judge)
    dual_resp = client.post(
        f"/api/v1/projects/{project_id}/eval/dual-arm", headers=architect_headers, json={}
    )
    assert dual_resp.status_code == 200
    ret_resp = client.post(
        f"/api/v1/projects/{project_id}/eval/retrieval", headers=architect_headers, json={}
    )
    assert ret_resp.status_code == 200
    judge_resp = client.post(
        f"/api/v1/projects/{project_id}/eval/judge",
        headers=architect_headers,
        json={"rows": [{"case_id": "1", "question": "Q", "expected": "Core API", "predicted": "Core API"}]},
    )
    assert judge_resp.status_code == 200
    assert len(client.get(f"/api/v1/projects/{project_id}/eval/runs", headers=architect_headers).json()) == 3

    # Synthesize CALM YAML, C4 JSON, Structurizr JSON
    calm_run = client.post(f"/api/v1/projects/{project_id}/synthesis", headers=architect_headers, json={})
    assert calm_run.status_code == 201
    calm_data = calm_run.json()
    assert calm_data["is_valid"] is True
    parsed_yaml = yaml.safe_load(calm_data["rendered_output"])
    assert parsed_yaml["name"] == "Core Banking"

    c4_run = client.post(
        f"/api/v1/projects/{project_id}/synthesis",
        headers=architect_headers,
        json={"output_target": "c4", "output_format": "json", "rebuild_ontology": False},
    )
    assert c4_run.status_code == 201
    assert json.loads(c4_run.json()["rendered_output"])["standard"] == "C4"

    run_id = c4_run.json()["id"]
    assert (
        client.get(
            f"/api/v1/projects/{project_id}/synthesis/runs/{run_id}", headers=architect_headers
        ).status_code
        == 200
    )
    assert (
        len(client.get(f"/api/v1/projects/{project_id}/synthesis/runs", headers=architect_headers).json())
        == 2
    )

    # Cleanup source & project
    assert (
        client.delete(
            f"/api/v1/projects/{project_id}/sources/{src_id}", headers=architect_headers
        ).status_code
        == 204
    )
    # Project deletion is soft-delete only and restricted to Super Users (admin)
    assert client.delete(f"/api/v1/projects/{project_id}", headers=architect_headers).status_code == 403
    assert client.delete(f"/api/v1/projects/{project_id}", headers=admin_headers).status_code == 204


def test_cli_end_to_end_local_mode(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runner = (
        CliRunner(mix_stderr=False)
        if "mix_stderr" in inspect.signature(CliRunner.__init__).parameters
        else CliRunner()
    )
    db_url = f"sqlite:///{tmp_path / 'cli.db'}"
    monkeypatch.setenv("ARCHSYNTH_ALLOWED_LOCAL_ROOTS", json.dumps([str(tmp_path)]))
    base_args = ["--database-url", db_url]

    assert runner.invoke(cli_app, [*base_args, "admin", "migrate"]).exit_code == 0
    assert runner.invoke(cli_app, [*base_args, "plugins", "list"]).exit_code == 0

    reg = runner.invoke(
        cli_app,
        [
            *base_args,
            "auth",
            "register",
            "--email",
            "dev@cli.io",
            "--name",
            "Dev",
            "--password",
            "Password123!",
        ],
    )
    assert reg.exit_code == 0
    login = runner.invoke(
        cli_app,
        [*base_args, "auth", "login", "--email", "dev@cli.io", "--password", "Password123!"],
    )
    assert login.exit_code == 0
    assert "access_token" in login.stdout

    proj_res = runner.invoke(
        cli_app,
        [
            *base_args,
            "project",
            "create",
            "--name",
            "CLI Demo",
            "--target",
            "structurizr",
            "--format",
            "yaml",
            "--ontology-engine",
            "nvidia_auto_ontology",
        ],
    )
    assert proj_res.exit_code == 0
    proj_id = json.loads(proj_res.stdout)["id"]

    assert runner.invoke(cli_app, [*base_args, "project", "list"]).exit_code == 0

    src_res = runner.invoke(
        cli_app,
        [
            *base_args,
            "source",
            "add",
            proj_id,
            "--plugin",
            "document",
            "--label",
            "Notes",
            "--config",
            json.dumps({"inline_content": "Customer uses Billing API", "title": "Notes"}),
        ],
    )
    assert src_res.exit_code == 0
    assert runner.invoke(cli_app, [*base_args, "source", "list", proj_id]).exit_code == 0
    assert (
        runner.invoke(
            cli_app, [*base_args, "chat", "send", proj_id, "-m", "Billing API uses Postgres"]
        ).exit_code
        == 0
    )
    assert runner.invoke(cli_app, [*base_args, "ontology", "discover", proj_id]).exit_code == 0
    assert runner.invoke(cli_app, [*base_args, "ontology", "validate", proj_id]).exit_code == 0
    assert runner.invoke(cli_app, [*base_args, "ontology", "query", proj_id, "-q", "Billing"]).exit_code == 0
    assert runner.invoke(cli_app, [*base_args, "eval", "benchmark", proj_id]).exit_code == 0
    assert runner.invoke(cli_app, [*base_args, "eval", "retrieval", proj_id]).exit_code == 0

    csv_path = tmp_path / "judge.csv"
    csv_path.write_text("case_id,question,expected,predicted\n1,Q,A,A\n", encoding="utf-8")
    assert runner.invoke(cli_app, [*base_args, "eval", "judge-csv", str(csv_path)]).exit_code == 0

    out_file = tmp_path / "out.yaml"
    synth_res = runner.invoke(
        cli_app,
        [*base_args, "synthesize", proj_id, "--target", "calm", "--format", "yaml", "--out", str(out_file)],
    )
    assert synth_res.exit_code == 0
    assert out_file.exists()
    assert "unique-id" in out_file.read_text(encoding="utf-8")
