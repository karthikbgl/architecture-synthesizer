"""Project template persistence repository."""

from __future__ import annotations

from typing import List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from archsynth.domain.templates import ProjectTemplateRecord
from archsynth.storage.models import ProjectTemplateORM


class TemplateSqlRepository:
    """SQL repository dedicated to reusable LangGraph/LangChain project templates."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def save(self, template: ProjectTemplateRecord, encrypted_default_config: str) -> ProjectTemplateRecord:
        with self._sessions() as session:
            existing = session.get(ProjectTemplateORM, template.id)
            stub = template.model_copy(deep=True)
            # Clear potentially sensitive config before storing plain JSON metadata
            stub.default_config.llm_config = {}
            stub.default_config.ontology_config = {}
            stub.default_config.telemetry_config = {}
            if existing is None:
                row = ProjectTemplateORM(
                    id=template.id,
                    name=template.name,
                    description=template.description,
                    orchestrator=template.orchestrator,
                    template_json=stub.model_dump_json(),
                    encrypted_default_config=encrypted_default_config,
                    created_by=template.created_by,
                    created_at=template.created_at,
                )
                session.add(row)
            else:
                existing.name = template.name
                existing.description = template.description
                existing.orchestrator = template.orchestrator
                existing.template_json = stub.model_dump_json()
                existing.encrypted_default_config = encrypted_default_config
            session.commit()
            return template

    def get(self, template_id: str) -> Optional[Tuple[ProjectTemplateRecord, str]]:
        with self._sessions() as session:
            row = session.get(ProjectTemplateORM, template_id)
            if row is None:
                return None
            return (
                ProjectTemplateRecord.model_validate_json(row.template_json),
                row.encrypted_default_config,
            )

    def list_all(self) -> List[Tuple[ProjectTemplateRecord, str]]:
        with self._sessions() as session:
            rows = session.scalars(
                select(ProjectTemplateORM).order_by(ProjectTemplateORM.created_at.asc())
            ).all()
            return [
                (
                    ProjectTemplateRecord.model_validate_json(r.template_json),
                    r.encrypted_default_config,
                )
                for r in rows
            ]

    def delete(self, template_id: str) -> bool:
        with self._sessions() as session:
            row = session.get(ProjectTemplateORM, template_id)
            if row is None:
                return False
            session.delete(row)
            session.commit()
            return True
