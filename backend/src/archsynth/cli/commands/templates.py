"""CLI commands for LangGraph/LangChain templates and one-command project spin-off."""

from __future__ import annotations

import json
from typing import Optional

import typer

from archsynth.cli.context import emit, get_cli_context
from archsynth.domain.models import ProjectConfig

router = typer.Typer(help="Manage LangGraph/LangChain templates and spin off projects directly.")


@router.command("list")
def template_list(ctx: typer.Context) -> None:
    cli = get_cli_context(ctx)
    templates = cli.container.templates.list_templates()
    emit([t.model_dump(mode="json") for t in templates])


@router.command("create")
def template_create(
    ctx: typer.Context,
    name: str = typer.Option(..., "--name"),
    description: str = typer.Option("", "--description"),
    orchestrator: str = typer.Option("langgraph", "--orchestrator", help="langgraph | langchain"),
    target: str = typer.Option("calm", "--target"),
    fmt: str = typer.Option("yaml", "--format"),
    llm: str = typer.Option("mock", "--llm"),
    llm_config_json: str = typer.Option("{}", "--llm-config", help="JSON LLM configuration"),
) -> None:
    cli = get_cli_context(ctx)
    cfg = ProjectConfig(
        output_target=target,
        output_format=fmt,
        llm_provider=llm,
        llm_config=json.loads(llm_config_json),
    )
    tpl = cli.container.templates.create_template(
        actor=cli.local_actor(),
        name=name,
        description=description,
        orchestrator=orchestrator,
        default_config=cfg,
    )
    emit(tpl.model_dump(mode="json"))


@router.command("spin-off")
def template_spin_off(
    ctx: typer.Context,
    template_id: str = typer.Argument(...),
    name: str = typer.Option(..., "--name"),
    description: str = typer.Option("", "--description"),
    llm: Optional[str] = typer.Option(None, "--llm"),
    llm_config_json: Optional[str] = typer.Option(None, "--llm-config"),
) -> None:
    cli = get_cli_context(ctx)
    overrides = {}
    if llm:
        overrides["llm_provider"] = llm
    if llm_config_json:
        overrides["llm_config"] = json.loads(llm_config_json)
    project = cli.container.templates.spin_off_project(
        actor=cli.local_actor(),
        template_id=template_id,
        name=name,
        description=description,
        config_overrides=overrides or None,
    )
    emit(project.model_dump(mode="json"))
