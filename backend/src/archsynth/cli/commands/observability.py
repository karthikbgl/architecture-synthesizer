"""CLI commands for Langfuse observability dashboard & traces."""

from __future__ import annotations

from typing import Optional

import typer

from archsynth.cli.context import emit, get_cli_context

router = typer.Typer(help="Inspect Langfuse observability KPIs, eval scores, and recent traces.")


@router.command("dashboard")
def obs_dashboard(
    ctx: typer.Context,
    project_id: Optional[str] = typer.Option(None, "--project-id"),
    limit: int = typer.Option(50, "--limit"),
) -> None:
    cli = get_cli_context(ctx)
    dash = cli.container.telemetry.get_dashboard(project_id=project_id, limit=limit)
    emit(dash.model_dump(mode="json"))


@router.command("traces")
def obs_traces(
    ctx: typer.Context,
    project_id: Optional[str] = typer.Option(None, "--project-id"),
    limit: int = typer.Option(50, "--limit"),
) -> None:
    cli = get_cli_context(ctx)
    traces = cli.container.telemetry.list_traces(project_id=project_id, limit=limit)
    emit([t.model_dump(mode="json") for t in traces])
