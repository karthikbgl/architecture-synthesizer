"""Langfuse observability trace persistence repository."""

from __future__ import annotations

from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from archsynth.domain.templates import TraceRecord
from archsynth.storage.models import TraceORM


class TelemetrySqlRepository:
    """SQL repository storing Langfuse-compatible traces for local dashboard inspection."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def save_trace(self, trace: TraceRecord) -> TraceRecord:
        with self._sessions() as session:
            row = TraceORM(
                id=trace.id,
                name=trace.name,
                project_id=trace.project_id or "",
                trace_json=trace.model_dump_json(),
                created_at=trace.created_at,
            )
            session.add(row)
            session.commit()
            return trace

    def list_traces(self, project_id: Optional[str] = None, limit: int = 100) -> List[TraceRecord]:
        with self._sessions() as session:
            stmt = select(TraceORM).order_by(TraceORM.created_at.desc()).limit(max(1, min(limit, 500)))
            if project_id:
                stmt = stmt.where(TraceORM.project_id == project_id)
            rows = session.scalars(stmt).all()
            return [TraceRecord.model_validate_json(r.trace_json) for r in rows]
