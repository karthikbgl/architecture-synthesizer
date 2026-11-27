"""CLI commands for the conversational architecture studio."""

from __future__ import annotations

import typer

from archsynth.cli.context import emit, get_cli_context

router = typer.Typer(help="Conversational architecture studio from the terminal.")


@router.command("send")
def chat_send(
    ctx: typer.Context,
    project_id: str = typer.Argument(...),
    message: str = typer.Option(..., "--message", "-m"),
) -> None:
    cli = get_cli_context(ctx)
    msgs = cli.container.conversations.send_message(cli.local_actor(), project_id, message)
    emit([m.model_dump(mode="json") for m in msgs])
