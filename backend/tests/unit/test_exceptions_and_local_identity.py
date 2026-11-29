"""Unit tests for FastAPI upstream exception handlers and LocalDirectoryAdapter."""

from __future__ import annotations

from typing import Any, Dict

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from archsynth.api.exceptions import register_exception_handlers
from archsynth.cli.app import app as cli_app
from archsynth.cli.context import CliContext, emit
from archsynth.domain.models import Role
from archsynth.plugins.identity.local import LocalDirectoryAdapter

pytestmark = pytest.mark.unit


def test_upstream_http_exception_handlers() -> None:
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/rate-limit")
    def raise_rate_limit() -> None:
        req = httpx.Request("GET", "https://api.github.com/repos/org/repo")
        resp = httpx.Response(403, headers={"x-ratelimit-remaining": "0"}, text="API rate limit", request=req)
        raise httpx.HTTPStatusError("rate limited", request=req, response=resp)

    @app.get("/upstream-500")
    def raise_upstream_500() -> None:
        req = httpx.Request("GET", "https://gitlab.example.com/api/v4/projects/1")
        resp = httpx.Response(500, text="Internal Server Error", request=req)
        raise httpx.HTTPStatusError("boom", request=req, response=resp)

    @app.get("/transport-err")
    def raise_transport_error() -> None:
        req = httpx.Request("GET", "https://confluence.example.com/rest/api")
        raise httpx.ConnectError("connection refused", request=req)

    client = TestClient(app)

    r1 = client.get("/rate-limit")
    assert r1.status_code == 502
    assert "rate limit exceeded" in r1.json()["detail"].lower()

    r2 = client.get("/upstream-500")
    assert r2.status_code == 502
    assert "HTTP 500" in r2.json()["detail"]

    r3 = client.get("/transport-err")
    assert r3.status_code == 502
    assert "network error" in r3.json()["detail"].lower()


def test_local_directory_adapter_authenticate_and_group_mapping() -> None:
    adapter = LocalDirectoryAdapter()
    assert adapter.authenticate("user@example.com", "secret") is None
    assert adapter.map_groups_to_role(["SuperUser"]) == Role.ADMIN
    assert adapter.map_groups_to_role(["architect"]) == Role.ARCHITECT
    assert adapter.map_groups_to_role(["read-only"]) == Role.VIEWER


def test_cli_remote_mode_dispatch(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    class _FakeRemoteClient:
        def get_json(self, url: str, **_kwargs: Any) -> Dict[str, Any]:
            calls.append(f"GET {url}")
            return {"ok": True, "url": url}

        def post_json(self, url: str, **_kwargs: Any) -> Dict[str, Any]:
            calls.append(f"POST {url}")
            return {"ok": True, "url": url}

    ctx = CliContext(api_url="http://127.0.0.1:8000/", token="tok-123")
    assert ctx.remote_headers()["Authorization"] == "Bearer tok-123"
    assert ctx.remote_client() is not None
    emit("plain-text-output")

    monkeypatch.setattr(CliContext, "remote_client", lambda _self: _FakeRemoteClient())
    runner = CliRunner()
    base = ["--api-url", "http://127.0.0.1:8000", "--token", "tok-123"]
    assert runner.invoke(cli_app, [*base, "plugins", "list"]).exit_code == 0
    assert (
        runner.invoke(
            cli_app,
            [
                *base,
                "auth",
                "register",
                "--email",
                "a@b.io",
                "--name",
                "A",
                "--password",
                "Password123!",
            ],
        ).exit_code
        == 0
    )
    assert (
        runner.invoke(
            cli_app,
            [*base, "auth", "login", "--email", "a@b.io", "--password", "Password123!"],
        ).exit_code
        == 0
    )
    assert runner.invoke(cli_app, [*base, "project", "create", "--name", "Demo"]).exit_code == 0
    assert runner.invoke(cli_app, [*base, "project", "list"]).exit_code == 0
    assert (
        runner.invoke(
            cli_app,
            [*base, "source", "add", "p1", "--plugin", "local_folder", "--label", "Repo"],
        ).exit_code
        == 0
    )
    assert len(calls) == 6
