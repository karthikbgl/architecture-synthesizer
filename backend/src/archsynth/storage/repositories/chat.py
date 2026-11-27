"""Conversational studio message persistence repository."""

from __future__ import annotations

import json
from typing import List

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from archsynth.domain.models import ChatMessageRecord
from archsynth.storage.models import ChatMessageORM


class ChatSqlRepository:
    """SQL repository dedicated to conversational UI/CLI turns."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def add(self, message: ChatMessageRecord) -> ChatMessageRecord:
        with self._sessions() as session:
            row = ChatMessageORM(
                id=message.id,
                project_id=message.project_id,
                sender=message.sender,
                content=message.content,
                metadata_json=json.dumps(message.metadata),
                created_at=message.created_at,
            )
            session.add(row)
            session.commit()
            return message

    def list_by_project(self, project_id: str) -> List[ChatMessageRecord]:
        with self._sessions() as session:
            stmt = (
                select(ChatMessageORM)
                .where(ChatMessageORM.project_id == project_id)
                .order_by(ChatMessageORM.created_at.asc())
            )
            rows = session.scalars(stmt).all()
            return [
                ChatMessageRecord(
                    id=r.id,
                    project_id=r.project_id,
                    sender=r.sender,
                    content=r.content,
                    metadata=json.loads(r.metadata_json),
                    created_at=r.created_at,
                )
                for r in rows
            ]
