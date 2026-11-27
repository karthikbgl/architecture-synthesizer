"""Shared CLI execution context supporting offline local mode and remote REST API mode."""

from __future__ import annotations

import secrets
from typing import Any, Dict, Optional

import typer

from archsynth.config import Settings, get_settings
from archsynth.container import AppContainer, build_container
from archsynth.domain.models import Role, UserRecord
from archsynth.utils.http import SafeHttpClient
from archsynth.utils.serialization import dumps_data


class CliContext:
    """Shared CLI runtime state supporting both offline local DB mode and remote API mode."""

    def __init__(
        self,
        api_url: Optional[str] = None,
        token: Optional[str] = None,
        actor_email: str = "cli-admin@local.dev",
        database_url: Optional[str] = None,
    ) -> None:
        self.api_url = api_url.rstrip("/") if api_url else None
        self.token = token
        self.actor_email = actor_email
        self._database_url = database_url
        self._container: Optional[AppContainer] = None

    @property
    def container(self) -> AppContainer:
        if self._container is None:
            settings = Settings(database_url=self._database_url) if self._database_url else get_settings()
            self._container = build_container(settings=settings)
        return self._container

    def local_actor(self) -> UserRecord:
        """Resolve or bootstrap local CLI user in offline local mode."""
        existing = self.container.repo.get_user_by_email(self.actor_email)
        if existing is not None:
            return existing[0]
        return self.container.auth.register(
            email=self.actor_email,
            full_name="CLI Architect",
            password=secrets.token_urlsafe(24),
            role=Role.ADMIN,
            allow_admin_bootstrap=True,
        )

    def remote_client(self) -> SafeHttpClient:
        return SafeHttpClient(allow_private=True)

    def remote_headers(self) -> Dict[str, str]:
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers


def get_cli_context(ctx: typer.Context) -> CliContext:
    """Retrieve initialized CliContext from Typer context."""
    obj = ctx.obj
    return obj if isinstance(obj, CliContext) else CliContext()


def emit(data: Any, fmt: str = "json") -> None:
    """Emit structured JSON/YAML or plain text to stdout."""
    if isinstance(data, str):
        typer.echo(data)
    else:
        typer.echo(dumps_data(data, fmt=fmt))
