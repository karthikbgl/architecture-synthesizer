"""Input source connector persistence repository."""

from __future__ import annotations

from typing import List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from archsynth.domain.models import SourceRecord
from archsynth.storage.models import SourceORM


class SourceSqlRepository:
    """SQL repository dedicated to attached project sources."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def create(self, source: SourceRecord, encrypted_config: str) -> SourceRecord:
        with self._sessions() as session:
            row = SourceORM(
                id=source.id,
                project_id=source.project_id,
                plugin_name=source.plugin_name,
                label=source.label,
                encrypted_config=encrypted_config,
                created_at=source.created_at,
            )
            session.add(row)
            session.commit()
            return source

    def list_by_project(self, project_id: str) -> List[Tuple[SourceRecord, str]]:
        with self._sessions() as session:
            stmt = (
                select(SourceORM)
                .where(SourceORM.project_id == project_id)
                .order_by(SourceORM.created_at.asc())
            )
            rows = session.scalars(stmt).all()
            return [
                (
                    SourceRecord(
                        id=r.id,
                        project_id=r.project_id,
                        plugin_name=r.plugin_name,
                        label=r.label,
                        config={},
                        created_at=r.created_at,
                    ),
                    r.encrypted_config,
                )
                for r in rows
            ]

    def update(
        self, project_id: str, source_id: str, label: str, encrypted_config: str
    ) -> Optional[SourceRecord]:
        with self._sessions() as session:
            stmt = select(SourceORM).where(SourceORM.id == source_id, SourceORM.project_id == project_id)
            row = session.scalar(stmt)
            if row is None:
                return None
            row.label = label
            row.encrypted_config = encrypted_config
            session.commit()
            session.refresh(row)
            return SourceRecord(
                id=row.id,
                project_id=row.project_id,
                plugin_name=row.plugin_name,
                label=row.label,
                config={},
                created_at=row.created_at,
            )

    def delete(self, project_id: str, source_id: str) -> bool:
        with self._sessions() as session:
            stmt = select(SourceORM).where(SourceORM.id == source_id, SourceORM.project_id == project_id)
            row = session.scalar(stmt)
            if row is None:
                return False
            session.delete(row)
            session.commit()
            return True
