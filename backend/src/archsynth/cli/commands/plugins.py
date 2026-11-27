"""CLI commands for inspecting registered plugins and JSON Schemas."""

from __future__ import annotations

from typing import Optional

import typer

from archsynth.cli.context import emit, get_cli_context
from archsynth.plugins.base import PluginCategory

router = typer.Typer(help="Inspect registered plugins and configuration JSON Schemas.")


@router.command("list")
def plugins_list(
    ctx: typer.Context,
    category: Optional[PluginCategory] = typer.Option(None, "--category"),
) -> None:
    cli = get_cli_context(ctx)
    if cli.api_url:
        params = {"category": category.value} if category else None
        res = cli.remote_client().get_json(
            f"{cli.api_url}/api/v1/plugins", headers=cli.remote_headers(), params=params
        )
        emit(res)
        return
    descs = cli.container.plugins.list_plugins(category=category)
    emit({k: [d.model_dump(mode="json") for d in v] for k, v in descs.items()})
