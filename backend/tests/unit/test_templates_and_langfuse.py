"""Unit and API/CLI tests for Langfuse observability, LangGraph/LangChain templates, and spin-off."""

from __future__ import annotations

import inspect
import json
from pathlib import Path
from typing import Any, Dict

import httpx
import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from archsynth.cli.app import app as cli_app
from archsynth.container import AppContainer
from archsynth.domain.errors import AuthorizationError
from archsynth.domain.models import ProjectConfig, Role
from archsynth.domain.templates import (
    ProjectTemplateRecord,
    SpanRecord,
    TraceRecord,
    TraceScore,
    WorkflowNodeSpec,
)
from archsynth.plugins.telemetry.langfuse_plugin import LangfuseTelemetryPlugin
from archsynth.plugins.telemetry.local_plugin import LocalTelemetryPlugin
from archsynth.plugins.workflows.langchain_engine import LangChainWorkflowPlugin
from archsynth.plugins.workflows.langgraph_engine import LangGraphWorkflowPlugin
from archsynth.utils.http import SafeHttpClient

pytestmark = pytest.mark.unit


def test_langgraph_and_langchain_workflow_plugins() -> None:
    lg_tpl = ProjectTemplateRecord(
        id="tpl-test-lg",
        name="LG Test",
        orchestrator="langgraph",
        workflow_nodes=[
            WorkflowNodeSpec(id="step1", stage="discover", next_node="step2"),
            WorkflowNodeSpec(id="step2", stage="validate", next_node=None, on_validation_error="step1"),
        ],
    )
    calls = {"discover": 0}

    def discover(st: Dict[str, Any]) -> Dict[str, Any]:
        calls["discover"] += 1
        st["validation_errors"] = ["retry-once"] if calls["discover"] == 1 else []
        return st

    lg = LangGraphWorkflowPlugin()
    out = lg.execute_template(lg_tpl, {}, {"discover": discover, "validate": lambda st: st})
    assert calls["discover"] == 2
    assert len(out["workflow_spans"]) == 4
    assert out["workflow_trace_meta"]["orchestrator"] == "langgraph"

    lc_tpl = ProjectTemplateRecord(
        id="tpl-test-lc",
        name="LC Test",
        orchestrator="langchain",
        workflow_nodes=[
            WorkflowNodeSpec(
                id="p1",
                stage="render",
                prompt_template="Render {project_name} as {output_target}",
            )
        ],
    )
    lc = LangChainWorkflowPlugin()
    lc_out = lc.execute_template(
        lc_tpl,
        {"project_name": "Orders", "output_target": "calm"},
        {"render": lambda st: st},
    )
    assert lc_out["rendered_prompt"] == "Render Orders as calm"
    assert lc_out["workflow_trace_meta"]["orchestrator"] == "langchain"


def test_langfuse_and_local_telemetry_plugins() -> None:
    captured: Dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("Authorization")
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(207, json={"successes": []})

    http_client = SafeHttpClient(allow_private=True, transport=httpx.MockTransport(handler))
    lf = LangfuseTelemetryPlugin(http_client=http_client)
    cfg = {
        "host": "http://localhost:3000",
        "public_key": "pk-lf-test",
        "secret_key": "sk-lf-test",
        "enabled": True,
    }
    assert lf.status(cfg)["remote_configured"] is True

    trace = TraceRecord(
        id="trc-1",
        name="synthesis.calm",
        project_id="prj-1",
        llm_provider="openai",
        llm_model="gpt-4o-mini",
        spans=[
            SpanRecord(
                id="spn-1",
                name="gen",
                span_type="generation",
                prompt_tokens=10,
                completion_tokens=20,
                latency_ms=12.5,
            )
        ],
        scores=[TraceScore(name="schema_valid", value=1.0)],
    )
    assert lf.emit_trace(trace, config=cfg) is True
    assert captured["url"].endswith("/api/public/ingestion")
    assert len(captured["body"]["batch"]) == 3
    assert lf.emit_trace(trace, config={"enabled": False}) is False

    local = LocalTelemetryPlugin()
    assert local.emit_trace(trace) is True
    assert local.status()["provider"] == "local"


def test_template_spin_off_and_langfuse_dashboard_api_and_cli(
    client: TestClient,
    container: AppContainer,
    architect_headers: Dict[str, str],
    tmp_path: Path,
) -> None:
    # List built-in templates
    tpls = client.get("/api/v1/templates", headers=architect_headers)
    assert tpls.status_code == 200
    assert len(tpls.json()) >= 4

    # Cannot delete built-in template
    actor = container.auth.register("a2@test.io", "A2", "Password123!", Role.ARCHITECT)
    with pytest.raises(AuthorizationError):
        container.templates.delete_template(actor, "tpl-enterprise-calm-langgraph")

    # Create custom LangChain template with LLM config
    create_tpl = client.post(
        "/api/v1/templates",
        headers=architect_headers,
        json={
            "name": "Custom OpenAI CALM",
            "description": "Template with configurable LLM settings",
            "orchestrator": "langchain",
            "default_config": {
                "output_target": "calm",
                "output_format": "yaml",
                "llm_provider": "mock",
                "llm_config": {"temperature": 0.2},
            },
            "default_sources": [
                {
                    "plugin_name": "document",
                    "label": "Starter Spec",
                    "config": {"inline_content": "User calls Order API", "title": "Starter"},
                }
            ],
        },
    )
    assert create_tpl.status_code == 201
    tpl_id = create_tpl.json()["id"]
    assert client.get(f"/api/v1/templates/{tpl_id}", headers=architect_headers).status_code == 200

    # Spin off new project directly from template
    spin = client.post(
        f"/api/v1/templates/{tpl_id}/spin-off",
        headers=architect_headers,
        json={"name": "Spun Off Orders", "llm_config": {"temperature": 0.1}},
    )
    assert spin.status_code == 201
    proj_id = spin.json()["id"]
    assert spin.json()["config"]["template_id"] == tpl_id

    # Synthesize through template -> emits Langfuse-compatible trace & code/doc provenance
    synth = client.post(f"/api/v1/projects/{proj_id}/synthesis", headers=architect_headers, json={})
    assert synth.status_code == 201
    synth_json = synth.json()
    assert synth_json["summary"]["orchestrator"] == "langchain"
    assert "Starter" in synth_json["summary"]["docs_processed"]
    assert len(synth_json["summary"]["processed_artifacts"]) >= 1
    assert "sourcesProcessed" in synth_json["rendered_output"]

    # Inspect Langfuse Observability Dashboard & Traces
    dash = client.get(f"/api/v1/observability/dashboard?project_id={proj_id}", headers=architect_headers)
    assert dash.status_code == 200
    assert dash.json()["total_traces"] >= 1
    assert dash.json()["total_generations"] >= 1
    assert dash.json()["avg_scores"]["schema_valid"] == 1.0

    traces = client.get(f"/api/v1/observability/traces?project_id={proj_id}", headers=architect_headers)
    assert traces.status_code == 200
    assert len(traces.json()) >= 1

    # Delete custom template
    assert client.delete(f"/api/v1/templates/{tpl_id}", headers=architect_headers).status_code == 204

    # CLI parity for templates & observability
    runner = (
        CliRunner(mix_stderr=False)
        if "mix_stderr" in inspect.signature(CliRunner.__init__).parameters
        else CliRunner()
    )
    db_url = f"sqlite:///{tmp_path / 'tpl_cli.db'}"
    base = ["--database-url", db_url]
    assert runner.invoke(cli_app, [*base, "template", "list"]).exit_code == 0
    created_cli = runner.invoke(
        cli_app,
        [
            *base,
            "template",
            "create",
            "--name",
            "CLI Graph",
            "--orchestrator",
            "langgraph",
            "--llm-config",
            '{"temperature": 0.1}',
        ],
    )
    assert created_cli.exit_code == 0
    cli_tpl_id = json.loads(created_cli.stdout)["id"]
    spun_cli = runner.invoke(
        cli_app,
        [*base, "template", "spin-off", cli_tpl_id, "--name", "CLI Spun Project"],
    )
    assert spun_cli.exit_code == 0
    assert runner.invoke(cli_app, [*base, "observability", "dashboard"]).exit_code == 0
    assert runner.invoke(cli_app, [*base, "observability", "traces"]).exit_code == 0

    # Verify ProjectConfig default fields
    assert ProjectConfig().telemetry_provider == "langfuse"
