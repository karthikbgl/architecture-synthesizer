"""CLI commands for attaching and listing pluggable input sources."""

from __future__ import annotations

import json

import typer

from archsynth.cli.context import emit, get_cli_context

router = typer.Typer(help="Attach local folders, GitHub/GitLab repos, Confluence, docs, or diagrams.")


@router.command("add")
def source_add(
    ctx: typer.Context,
    project_id: str = typer.Argument(...),
    plugin: str = typer.Option(
        ...,
        "--plugin",
        help="local_folder | github | gitlab | confluence | document | diagram | conversational",
    ),
    label: str = typer.Option(..., "--label"),
    config_json: str = typer.Option("{}", "--config", help="JSON configuration string for plugin"),
) -> None:
    cli = get_cli_context(ctx)
    parsed_cfg = json.loads(config_json)
    if cli.api_url:
        res = cli.remote_client().post_json(
            f"{cli.api_url}/api/v1/projects/{project_id}/sources",
            json_body={"plugin_name": plugin, "label": label, "config": parsed_cfg},
            headers=cli.remote_headers(),
        )
        emit(res)
        return
    src = cli.container.sources.attach_source(cli.local_actor(), project_id, plugin, label, parsed_cfg)
    emit(src.model_dump(mode="json"))


@router.command("list")
def source_list(ctx: typer.Context, project_id: str = typer.Argument(...)) -> None:
    cli = get_cli_context(ctx)
    sources = cli.container.sources.list_sources(cli.local_actor(), project_id)
    emit([s.model_dump(mode="json") for s in sources])
