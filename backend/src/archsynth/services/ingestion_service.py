"""Ingestion facade delegating to SourceService, UploadService, and ConversationService."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from archsynth.domain.models import ChatMessageRecord, IngestedArtifact, SourceRecord, UserRecord
from archsynth.services.conversation_service import ConversationService
from archsynth.services.source_service import SourceService
from archsynth.services.upload_service import UploadService


class IngestionService:
    """Thin facade coordinating SourceService, UploadService, and ConversationService."""

    def __init__(
        self,
        sources: SourceService,
        uploads: UploadService,
        conversations: ConversationService,
    ) -> None:
        self._sources = sources
        self._uploads = uploads
        self._conversations = conversations

    def attach_source(
        self,
        actor: UserRecord,
        project_id: str,
        plugin_name: str,
        label: str,
        config: Dict[str, Any],
    ) -> SourceRecord:
        return self._sources.attach_source(actor, project_id, plugin_name, label, config)

    def list_sources(
        self, actor: UserRecord, project_id: str, include_secrets: bool = False
    ) -> List[SourceRecord]:
        return self._sources.list_sources(actor, project_id, include_secrets=include_secrets)

    def delete_source(self, actor: UserRecord, project_id: str, source_id: str) -> None:
        self._sources.delete_source(actor, project_id, source_id)

    def save_uploaded_file(
        self,
        actor: UserRecord,
        project_id: str,
        filename: str,
        content_bytes: bytes,
        caption: str = "",
    ) -> SourceRecord:
        return self._uploads.save_uploaded_file(actor, project_id, filename, content_bytes, caption)

    def send_chat_message(self, actor: UserRecord, project_id: str, content: str) -> List[ChatMessageRecord]:
        return self._conversations.send_message(actor, project_id, content)

    def list_chat_messages(self, actor: UserRecord, project_id: str) -> List[ChatMessageRecord]:
        return self._conversations.list_messages(actor, project_id)

    def collect_artifacts(
        self,
        actor: UserRecord,
        project_id: str,
        read_channels: Optional[List[str]] = None,
    ) -> List[IngestedArtifact]:
        return self._sources.collect_artifacts(actor, project_id, read_channels=read_channels)
