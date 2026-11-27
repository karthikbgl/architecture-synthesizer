"""CLI commands for project creation, listing, and plugin configuration."""

from __future__ import annotations

import json
from typing import Optional

import typer

from archsynth.cli.context import emit, get_cli_context
from archsynth.domain.models import ProjectConfig

router = typer.Typer(help="Create, list, inspect, and configure projects.")


@router.command("create")
def project_create(
    ctx: typer.Context,
    name: str = typer.Option(..., "--name"),
    description: str = typer.Option("", "--description"),
    target: str = typer.Option("calm", "--target", help="c4 | structurizr | calm | ontology_graph"),
    fmt: str = typer.Option("json", "--format", help="json | yaml"),
    llm: str = typer.Option("mock", "--llm", help="mock | openai | anthropic | gemini | ollama"),
    llm_config_json: str = typer.Option("{}", "--llm-config", help="JSON LLM provider settings"),
    ontology_engine: str = typer.Option("native_graph", "--ontology-engine"),
    eval_engine: str = typer.Option("native_eval", "--eval-engine"),
    template_id: Optional[str] = typer.Option(None, "--template-id"),
) -> None:
    cli = get_cli_context(ctx)
    cfg = ProjectConfig(
        output_target=target,
        output_format=fmt,
        llm_provider=llm,
        llm_config=json.loads(llm_config_json),
        ontology_engine=ontology_engine,
        eval_engine=eval_engine,
        template_id=template_id,
    )
    if cli.api_url:
        res = cli.remote_client().post_json(
            f"{cli.api_url}/api/v1/projects",
            json_body={"name": name, "description": description, "config": cfg.model_dump()},
            headers=cli.remote_headers(),
        )
        emit(res)
        return
    proj = cli.container.projects.create_project(cli.local_actor(), name, description, cfg)
    emit(proj.model_dump(mode="json"))


@router.command("list")
def project_list(ctx: typer.Context) -> None:
    cli = get_cli_context(ctx)
    if cli.api_url:
        res = cli.remote_client().get_json(f"{cli.api_url}/api/v1/projects", headers=cli.remote_headers())
        emit(res)
        return
    projects = cli.container.projects.list_projects(cli.local_actor())
    emit([p.model_dump(mode="json") for p in projects])
