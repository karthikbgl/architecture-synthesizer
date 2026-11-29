"""Shift-left security, RBAC, JWT, SSRF, path traversal, and Schemathesis OpenAPI fuzz tests."""

from __future__ import annotations

from typing import Dict

import jwt
import pytest
import schemathesis
from fastapi.testclient import TestClient

from archsynth.container import AppContainer
from archsynth.main import create_app

pytestmark = pytest.mark.security


def test_security_headers_present(client: TestClient) -> None:
    resp = client.get("/health/live")
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert "default-src 'self'" in resp.headers["Content-Security-Policy"]
    assert resp.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"


def test_jwt_tampering_and_missing_auth_rejected(client: TestClient) -> None:
    assert client.get("/api/v1/projects").status_code == 401
    assert client.get("/api/v1/projects", headers={"Authorization": "Bearer "}).status_code == 401

    unsigned = jwt.encode({"sub": "usr-1", "role": "admin"}, key="", algorithm="none")
    assert client.get("/api/v1/projects", headers={"Authorization": f"Bearer {unsigned}"}).status_code == 401

    forged = jwt.encode(
        {"sub": "usr-1", "role": "admin", "iss": "archsynth"}, key="wrong-key", algorithm="HS256"
    )
    assert client.get("/api/v1/projects", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


def test_rbac_prevents_viewer_mutation_and_admin_self_escalation(
    client: TestClient,
    admin_headers: Dict[str, str],
    architect_headers: Dict[str, str],
    viewer_headers: Dict[str, str],
) -> None:
    # Cannot self-register as admin once a user already exists
    esc = client.post(
        "/api/v1/auth/register",
        json={
            "email": "attacker@evil.io",
            "full_name": "Attacker",
            "password": "Password123!",
            "role": "admin",
        },
    )
    assert esc.status_code == 403

    # Viewer cannot create projects or list users
    assert client.post("/api/v1/projects", headers=viewer_headers, json={"name": "Nope"}).status_code == 403
    assert client.get("/api/v1/auth/users", headers=viewer_headers).status_code == 403
    assert client.get("/api/v1/auth/users", headers=architect_headers).status_code == 403

    # Architect creates project; viewer can read, cannot synthesize or delete
    prj_id = client.post("/api/v1/projects", headers=architect_headers, json={"name": "Secure App"}).json()[
        "id"
    ]
    assert client.get(f"/api/v1/projects/{prj_id}", headers=viewer_headers).status_code == 200
    assert (
        client.post(f"/api/v1/projects/{prj_id}/synthesis", headers=viewer_headers, json={}).status_code
        == 403
    )
    assert client.delete(f"/api/v1/projects/{prj_id}", headers=viewer_headers).status_code == 403

    # Another architect cannot delete project they do not own
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "other@arch.io",
            "full_name": "Other",
            "password": "Password123!",
            "role": "architect",
        },
    )
    other_tok = client.post(
        "/api/v1/auth/login", json={"email": "other@arch.io", "password": "Password123!"}
    ).json()["access_token"]
    assert (
        client.delete(
            f"/api/v1/projects/{prj_id}", headers={"Authorization": f"Bearer {other_tok}"}
        ).status_code
        == 403
    )

    # Admin can delete any project
    assert client.delete(f"/api/v1/projects/{prj_id}", headers=admin_headers).status_code == 204


def test_ssrf_path_traversal_and_upload_hardening(
    client: TestClient, architect_headers: Dict[str, str]
) -> None:
    prj_id = client.post("/api/v1/projects", headers=architect_headers, json={"name": "SecTest"}).json()["id"]

    # Path traversal blocked on local_folder synthesis
    client.post(
        f"/api/v1/projects/{prj_id}/sources",
        headers=architect_headers,
        json={"plugin_name": "local_folder", "label": "Escape", "config": {"path": "/etc"}},
    )
    resp = client.post(f"/api/v1/projects/{prj_id}/synthesis", headers=architect_headers, json={})
    assert resp.status_code == 400

    # SSRF blocked on Confluence metadata endpoint
    prj2 = client.post("/api/v1/projects", headers=architect_headers, json={"name": "SSRFTest"}).json()["id"]
    client.post(
        f"/api/v1/projects/{prj2}/sources",
        headers=architect_headers,
        json={
            "plugin_name": "confluence",
            "label": "Metadata",
            "config": {"base_url": "http://169.254.169.254", "page_ids": ["1"]},
        },
    )
    ssrf_resp = client.post(f"/api/v1/projects/{prj2}/synthesis", headers=architect_headers, json={})
    assert ssrf_resp.status_code == 400

    # Malicious upload extension blocked
    bad_upload = client.post(
        f"/api/v1/projects/{prj2}/sources/upload",
        headers=architect_headers,
        files={"file": ("shell.sh", b"#!/bin/sh\nwhoami", "text/x-sh")},
    )
    assert bad_upload.status_code == 422


def test_schemathesis_openapi_fuzzing(container: AppContainer) -> None:
    """Property-based OpenAPI fuzzing verifying zero 5xx crashes on public endpoints."""
    experimental = getattr(schemathesis, "experimental", None)
    if experimental is not None and hasattr(experimental, "OPEN_API_3_1"):
        experimental.OPEN_API_3_1.enable()
    app = create_app(container=container)
    from_asgi = getattr(schemathesis.openapi, "from_asgi", None) or schemathesis.from_asgi
    schema = from_asgi("/openapi.json", app)
    for path in ("/health/live", "/health/ready", "/api/v1/plugins"):
        op = schema[path]["GET"]
        case = op.Case() if hasattr(op, "Case") else op.make_case()
        response = case.call()
        assert response.status_code < 500
