"""12-Factor admin CLI commands (migrate, seed-admin, serve)."""

from __future__ import annotations

import typer
import uvicorn

from archsynth.cli.context import emit, get_cli_context
from archsynth.domain.models import Role

router = typer.Typer(help="12-Factor admin commands (migrate, seed-admin, serve).")


@router.command("migrate")
def admin_migrate(ctx: typer.Context) -> None:
    cli = get_cli_context(ctx)
    cli.container.repo.init_schema()
    typer.echo("Database schema initialized successfully.")


@router.command("seed-admin")
def admin_seed(
    ctx: typer.Context,
    email: str = typer.Option("admin@archsynth.local", "--email"),
    password: str = typer.Option(..., "--password", hide_input=True),
) -> None:
    cli = get_cli_context(ctx)
    user = cli.container.auth.register(
        email=email,
        full_name="Platform Admin",
        password=password,
        role=Role.ADMIN,
        allow_admin_bootstrap=True,
    )
    emit(user.model_dump(mode="json"))


@router.command("serve")
def admin_serve(
    host: str = typer.Option("127.0.0.1", "--host"),
    port: int = typer.Option(8000, "--port"),
) -> None:  # pragma: no cover
    uvicorn.run("archsynth.main:app", host=host, port=port, reload=False)
