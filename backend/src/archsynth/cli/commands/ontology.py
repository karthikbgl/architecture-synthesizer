"""CLI commands for the 5-stage semantic ontology lifecycle."""

from __future__ import annotations

from typing import Optional

import typer

from archsynth.cli.context import emit, get_cli_context

router = typer.Typer(help="Run Discover -> Ground -> Validate -> Query -> Learn ontology lifecycle.")


@router.command("discover")
def ontology_discover(
    ctx: typer.Context,
    project_id: str = typer.Argument(...),
    engine: Optional[str] = typer.Option(None, "--engine", help="native_graph | nvidia_auto_ontology"),
) -> None:
    cli = get_cli_context(ctx)
    ont = cli.container.ontology.build_ontology(cli.local_actor(), project_id, engine_override=engine)
    emit(ont.model_dump(mode="json"))


@router.command("validate")
def ontology_validate(ctx: typer.Context, project_id: str = typer.Argument(...)) -> None:
    cli = get_cli_context(ctx)
    report = cli.container.ontology.validate_ontology(cli.local_actor(), project_id)
    emit(report.model_dump(mode="json"))


@router.command("query")
def ontology_query(
    ctx: typer.Context,
    project_id: str = typer.Argument(...),
    question: str = typer.Option(..., "--question", "-q"),
    top_k: int = typer.Option(5, "--top-k"),
) -> None:
    cli = get_cli_context(ctx)
    result = cli.container.ontology.query_ontology(cli.local_actor(), project_id, question, top_k=top_k)
    emit(result.model_dump(mode="json"))
