"""Project & encrypted configuration persistence repository."""

from __future__ import annotations

from typing import List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from archsynth.domain.models import ProjectRecord, utc_now
from archsynth.storage.models import ProjectORM


class ProjectSqlRepository:
    """SQL repository dedicated to architecture projects."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def create(self, project: ProjectRecord, encrypted_config: str) -> ProjectRecord:
        with self._sessions() as session:
            row = ProjectORM(
                id=project.id,
                name=project.name,
                description=project.description,
                owner_id=project.owner_id,
                encrypted_config=encrypted_config,
                created_at=project.created_at,
                updated_at=project.updated_at,
            )
            session.add(row)
            session.commit()
            return project

    def get(self, project_id: str, include_deleted: bool = False) -> Optional[Tuple[ProjectRecord, str]]:
        with self._sessions() as session:
            row = session.get(ProjectORM, project_id)
            if row is None or (not include_deleted and row.deleted_at is not None):
                return None
            return (self._to_stub(row), row.encrypted_config)

    def list_all(
        self, owner_id: Optional[str] = None, include_deleted: bool = False
    ) -> List[Tuple[ProjectRecord, str]]:
        with self._sessions() as session:
            stmt = select(ProjectORM).order_by(ProjectORM.updated_at.desc())
            if not include_deleted:
                stmt = stmt.where(ProjectORM.deleted_at.is_(None))
            if owner_id is not None:
                stmt = stmt.where(ProjectORM.owner_id == owner_id)
            rows = session.scalars(stmt).all()
            return [(self._to_stub(r), r.encrypted_config) for r in rows]

    def update(self, project: ProjectRecord, encrypted_config: str) -> Optional[ProjectRecord]:
        with self._sessions() as session:
            row = session.get(ProjectORM, project.id)
            if row is None or row.deleted_at is not None:
                return None
            row.name = project.name
            row.description = project.description
            row.encrypted_config = encrypted_config
            row.updated_at = project.updated_at
            session.commit()
            return project

    def delete(self, project_id: str, deleted_by: Optional[str] = None) -> bool:
        """Soft-delete a project by stamping `deleted_at` and `deleted_by` (never hard-deletes)."""
        with self._sessions() as session:
            row = session.get(ProjectORM, project_id)
            if row is None or row.deleted_at is not None:
                return False
            now = utc_now()
            row.deleted_at = now
            row.deleted_by = deleted_by
            row.updated_at = now
            session.commit()
            return True

    @staticmethod
    def _to_stub(row: ProjectORM) -> ProjectRecord:
        return ProjectRecord(
            id=row.id,
            name=row.name,
            description=row.description,
            owner_id=row.owner_id,
            created_at=row.created_at,
            updated_at=row.updated_at,
            deleted_at=row.deleted_at,
            deleted_by=row.deleted_by,
        )
