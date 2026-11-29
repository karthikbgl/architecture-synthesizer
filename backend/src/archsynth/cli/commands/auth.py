"""CLI commands for authentication and RBAC user management."""

from __future__ import annotations

import typer

from archsynth.api.schemas import TokenResponse
from archsynth.cli.context import emit, get_cli_context
from archsynth.domain.models import Role

router = typer.Typer(help="Authenticate and manage RBAC users.")


@router.command("register")
def auth_register(
    ctx: typer.Context,
    email: str = typer.Option(..., "--email"),
    name: str = typer.Option(..., "--name"),
    password: str = typer.Option(..., "--password", hide_input=True),
    role: Role = typer.Option(Role.ARCHITECT, "--role"),
) -> None:
    cli = get_cli_context(ctx)
    if cli.api_url:
        res = cli.remote_client().post_json(
            f"{cli.api_url}/api/v1/auth/register",
            json_body={"email": email, "full_name": name, "password": password, "role": role.value},
            headers=cli.remote_headers(),
        )
        emit(res)
        return
    user = cli.container.auth.register(email=email, full_name=name, password=password, role=role)
    emit(user.model_dump(mode="json"))


@router.command("login")
def auth_login(
    ctx: typer.Context,
    email: str = typer.Option(..., "--email"),
    password: str = typer.Option(..., "--password", hide_input=True),
) -> None:
    cli = get_cli_context(ctx)
    if cli.api_url:
        res = cli.remote_client().post_json(
            f"{cli.api_url}/api/v1/auth/login",
            json_body={"email": email, "password": password},
            headers=cli.remote_headers(),
        )
        emit(res)
        return
    user, token = cli.container.auth.authenticate(email, password)
    emit(TokenResponse(access_token=token, user=user).model_dump(mode="json"))
