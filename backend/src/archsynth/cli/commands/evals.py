"""CLI commands for Native & NVIDIA auto-ontology-eval workflows."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer

from archsynth.cli.context import emit, get_cli_context

router = typer.Typer(
    help="Run Native & NVIDIA auto-ontology-eval benchmarks, retrieval, and standalone judge."
)


@router.command("benchmark")
def eval_benchmark(
    ctx: typer.Context,
    project_id: str = typer.Argument(...),
    engine: Optional[str] = typer.Option(None, "--engine", help="native_eval | nvidia_auto_ontology_eval"),
) -> None:
    cli = get_cli_context(ctx)
    report = cli.container.evals.run_dual_arm_benchmark(cli.local_actor(), project_id, engine_override=engine)
    emit(report.model_dump(mode="json"))


@router.command("retrieval")
def eval_retrieval(
    ctx: typer.Context,
    project_id: str = typer.Argument(...),
    engine: Optional[str] = typer.Option(None, "--engine"),
) -> None:
    cli = get_cli_context(ctx)
    report = cli.container.evals.run_retrieval_eval(cli.local_actor(), project_id, engine_override=engine)
    emit(report.model_dump(mode="json"))


@router.command("judge-csv")
def eval_judge_csv(
    ctx: typer.Context,
    csv_file: Path = typer.Argument(..., help="CSV file with columns case_id,question,expected,predicted"),
    llm: str = typer.Option("mock", "--llm"),
) -> None:
    cli = get_cli_context(ctx)
    report = cli.container.evals.judge_csv(csv_file, llm_provider_name=llm)
    emit(report.model_dump(mode="json"))
