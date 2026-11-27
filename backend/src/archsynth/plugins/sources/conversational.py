"""Conversational UI/CLI source plugin turning chat transcripts into architecture artifacts."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from archsynth.domain.models import IngestedArtifact
from archsynth.plugins.base import SourcePlugin


class ConversationalSourceConfig(BaseModel):
    """Configuration for ingesting conversational UI/CLI transcripts."""

    include_assistant_messages: bool = Field(
        default=False,
        description="Whether to include assistant replies alongside user architecture statements.",
    )
    inline_notes: List[str] = Field(
        default_factory=list,
        description="Optional standalone architecture statements supplied directly.",
    )


class ConversationalSourcePlugin(SourcePlugin):
    """Reads project conversation history or inline Q&A statements."""

    name = "conversational"
    display_name = "Conversational UI"
    description = "Ingests interactive architecture Q&A and chat transcripts."
    config_model = ConversationalSourceConfig

    def ingest(
        self,
        source_id: str,
        config: Dict[str, Any],
        context: Optional[Dict[str, Any]] = None,
    ) -> List[IngestedArtifact]:
        parsed = ConversationalSourceConfig.model_validate(config)
        messages = (context or {}).get("chat_messages", [])
        lines: List[str] = []
        for msg in messages:
            sender = getattr(msg, "sender", None) or (msg.get("sender") if isinstance(msg, dict) else "user")
            raw_content = getattr(msg, "content", None) or (
                msg.get("content") if isinstance(msg, dict) else ""
            )
            content = str(raw_content or "").strip()
            include_msg = sender == "user" or (parsed.include_assistant_messages and sender == "assistant")
            if include_msg and content:
                lines.append(f"[{sender}] {content}")
        for note in parsed.inline_notes:
            if note.strip():
                lines.append(f"[note] {note.strip()}")
        if not lines:
            return []
        return [
            IngestedArtifact(
                source_id=source_id,
                plugin_name=self.name,
                artifact_type="conversation",
                title="Conversational Architecture Transcript",
                content="\n".join(lines),
                location="chat://project",
                metadata={"message_count": len(lines)},
            )
        ]
