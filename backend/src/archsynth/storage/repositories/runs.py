"""Synthesis and ontology evaluation run persistence repository."""

from __future__ import annotations

import json
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from archsynth.domain.models import EvalRunRecord, SynthesisRunRecord
from archsynth.storage.models import EvalRunORM, SynthesisRunORM


class RunSqlRepository:
    """SQL repository dedicated to synthesis outputs and evaluation benchmark runs."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def create_synthesis_run(self, run: SynthesisRunRecord) -> SynthesisRunRecord:
        with self._sessions() as session:
            row = SynthesisRunORM(
                id=run.id,
                project_id=run.project_id,
                output_target=run.output_target,
                output_format=run.output_format,
                ontology_engine=run.ontology_engine,
                llm_provider=run.llm_provider,
                rendered_output=run.rendered_output,
                validation_errors_json=json.dumps(run.validation_errors),
                is_valid=run.is_valid,
                summary_json=json.dumps(run.summary),
                created_at=run.created_at,
            )
            session.add(row)
            session.commit()
            return run

    def list_synthesis_runs(self, project_id: str) -> List[SynthesisRunRecord]:
        with self._sessions() as session:
            stmt = (
                select(SynthesisRunORM)
                .where(SynthesisRunORM.project_id == project_id)
                .order_by(SynthesisRunORM.created_at.desc())
            )
            rows = session.scalars(stmt).all()
            return [self._to_synthesis_run(r) for r in rows]

    def get_synthesis_run(self, run_id: str) -> Optional[SynthesisRunRecord]:
        with self._sessions() as session:
            row = session.get(SynthesisRunORM, run_id)
            return self._to_synthesis_run(row) if row is not None else None

    def update_synthesis_run(self, run: SynthesisRunRecord) -> Optional[SynthesisRunRecord]:
        with self._sessions() as session:
            row = session.get(SynthesisRunORM, run.id)
            if row is None:
                return None
            row.rendered_output = run.rendered_output
            row.validation_errors_json = json.dumps(run.validation_errors)
            row.is_valid = run.is_valid
            row.summary_json = json.dumps(run.summary)
            session.commit()
            return self._to_synthesis_run(row)

    def create_eval_run(self, run: EvalRunRecord) -> EvalRunRecord:
        with self._sessions() as session:
            row = EvalRunORM(
                id=run.id,
                project_id=run.project_id,
                eval_engine=run.eval_engine,
                eval_mode=run.eval_mode,
                metrics_json=json.dumps(run.metrics),
                details_json=json.dumps(run.details),
                notes=run.notes or "",
                created_at=run.created_at,
            )
            session.add(row)
            session.commit()
            return run

    def list_eval_runs(self, project_id: str) -> List[EvalRunRecord]:
        with self._sessions() as session:
            stmt = (
                select(EvalRunORM)
                .where(EvalRunORM.project_id == project_id)
                .order_by(EvalRunORM.created_at.desc())
            )
            rows = session.scalars(stmt).all()
            return [
                EvalRunRecord(
                    id=r.id,
                    project_id=r.project_id,
                    eval_engine=r.eval_engine,
                    eval_mode=r.eval_mode,
                    metrics=json.loads(r.metrics_json),
                    details=json.loads(r.details_json),
                    notes=r.notes or None,
                    created_at=r.created_at,
                )
                for r in rows
            ]

    @staticmethod
    def _to_synthesis_run(row: SynthesisRunORM) -> SynthesisRunRecord:
        return SynthesisRunRecord(
            id=row.id,
            project_id=row.project_id,
            output_target=row.output_target,
            output_format=row.output_format,
            ontology_engine=row.ontology_engine,
            llm_provider=row.llm_provider,
            rendered_output=row.rendered_output,
            validation_errors=json.loads(row.validation_errors_json),
            is_valid=row.is_valid,
            summary=json.loads(row.summary_json),
            created_at=row.created_at,
        )
