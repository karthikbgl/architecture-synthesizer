"""Root Typer CLI entrypoint composing modular CLI command groups."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer

from archsynth.cli.commands import (
    admin,
    auth,
    chat,
    evals,
    observability,
    ontology,
    plugins,
    projects,
    sources,
    templates,
)
from archsynth.cli.context import CliContext, get_cli_context
from archsynth.domain.errors import ArchSynthError

app = typer.Typer(
    name="archsynth",
    help="ArchSynth CLI — Ontology-driven, plug-and-play architecture synthesis (C4, Structurizr, CALM).",
    no_args_is_help=True,
)
app.add_typer(auth.router, name="auth")
app.add_typer(plugins.router, name="plugins")
app.add_typer(projects.router, name="project")
app.add_typer(templates.router, name="template")
app.add_typer(observability.router, name="observability")
app.add_typer(sources.router, name="source")
app.add_typer(chat.router, name="chat")
app.add_typer(ontology.router, name="ontology")
app.add_typer(evals.router, name="eval")
app.add_typer(admin.router, name="admin")


@app.callback()
def root_callback(
    ctx: typer.Context,
    api_url: Optional[str] = typer.Option(
        None, "--api-url", envvar="ARCHSYNTH_API_URL", help="Optional remote ArchSynth API URL."
    ),
    token: Optional[str] = typer.Option(
        None, "--token", envvar="ARCHSYNTH_API_TOKEN", help="Bearer JWT token for remote mode."
    ),
    actor_email: str = typer.Option("cli-admin@local.dev", "--actor-email", help="Local CLI actor email."),
    database_url: Optional[str] = typer.Option(
        None, "--database-url", envvar="ARCHSYNTH_DATABASE_URL", help="Override local database URL."
    ),
) -> None:
    ctx.obj = CliContext(
        api_url=api_url,
        token=token,
        actor_email=actor_email,
        database_url=database_url,
    )


@app.command("synthesize")
def synthesize_cmd(
    ctx: typer.Context,
    project_id: str = typer.Argument(...),
    target: Optional[str] = typer.Option(None, "--target", help="c4 | structurizr | calm | ontology_graph"),
    fmt: Optional[str] = typer.Option(None, "--format", help="json | yaml"),
    out: Optional[Path] = typer.Option(None, "--out", "-o", help="Write rendered output to file"),
) -> None:
    cli = get_cli_context(ctx)
    run = cli.container.synthesis.synthesize(
        cli.local_actor(),
        project_id,
        output_target_override=target,
        output_format_override=fmt,
    )
    if out is not None:
        out.write_text(run.rendered_output, encoding="utf-8")
        typer.echo(f"Wrote {run.output_target} ({run.output_format}) to {out}")
    else:
        typer.echo(run.rendered_output)


def main() -> None:  # pragma: no cover
    try:
        app()
    except ArchSynthError as exc:
        typer.echo(f"Error: {exc.message}", err=True)
        raise typer.Exit(code=1) from exc
