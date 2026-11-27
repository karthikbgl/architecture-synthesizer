"""Versioned ontology snapshot persistence repository."""

from __future__ import annotations

from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from archsynth.domain.ontology import ArchitectureOntology
from archsynth.storage.models import OntologySnapshotORM


class OntologySqlRepository:
    """SQL repository dedicated to versioned ArchitectureOntology snapshots."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def save(self, ontology: ArchitectureOntology) -> ArchitectureOntology:
        with self._sessions() as session:
            row = OntologySnapshotORM(
                project_id=ontology.project_id,
                version=ontology.version,
                engine=ontology.engine,
                ontology_json=ontology.model_dump_json(),
            )
            session.add(row)
            session.commit()
            return ontology

    def get_latest(self, project_id: str) -> Optional[ArchitectureOntology]:
        with self._sessions() as session:
            stmt = (
                select(OntologySnapshotORM)
                .where(OntologySnapshotORM.project_id == project_id)
                .order_by(OntologySnapshotORM.id.desc())
                .limit(1)
            )
            row = session.scalar(stmt)
            return ArchitectureOntology.model_validate_json(row.ontology_json) if row else None
