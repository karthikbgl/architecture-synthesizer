"""Ontology evaluation service (Dual-Arm Benchmark, Retrieval, Standalone Judge)."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import List, Optional, Sequence

from archsynth.config import Settings
from archsynth.domain.errors import PluginError
from archsynth.domain.eval_models import (
    DualArmBenchmarkReport,
    EvalBenchmarkCase,
    JudgeReport,
    JudgeRow,
    RetrievalCase,
    RetrievalReport,
)
from archsynth.domain.models import EvalRunRecord, Role, UserRecord
from archsynth.domain.ontology import ArchitectureOntology
from archsynth.domain.templates import TraceScore
from archsynth.plugins.eval.nvidia_auto_ontology_eval import NvidiaAutoOntologyEvalPlugin
from archsynth.plugins.registry import PluginRegistry
from archsynth.services.auth_service import AuthService
from archsynth.services.ingestion_service import IngestionService
from archsynth.services.ontology_service import OntologyService
from archsynth.services.project_service import ProjectService
from archsynth.services.telemetry_service import TelemetryService
from archsynth.storage.base import Repository


class EvalService:
    """Runs and persists Native & NVIDIA auto-ontology-eval evaluation pipelines."""

    def __init__(
        self,
        repo: Repository,
        registry: PluginRegistry,
        project_service: ProjectService,
        ingestion_service: IngestionService,
        ontology_service: OntologyService,
        settings: Settings,
        telemetry_service: Optional[TelemetryService] = None,
    ) -> None:
        self._repo = repo
        self._registry = registry
        self._projects = project_service
        self._ingestion = ingestion_service
        self._ontology = ontology_service
        self._settings = settings
        self._telemetry = telemetry_service

    def run_dual_arm_benchmark(
        self,
        actor: UserRecord,
        project_id: str,
        cases: Optional[Sequence[EvalBenchmarkCase]] = None,
        engine_override: Optional[str] = None,
    ) -> DualArmBenchmarkReport:
        """Compare raw baseline vs. ontology-grounded synthesis/answering."""
        AuthService.require_roles(actor, [Role.ADMIN, Role.ARCHITECT])
        project = self._projects.get_project(actor, project_id, include_secrets=True)
        ontology = self._ontology.get_ontology(actor, project_id)
        if not ontology.entities:
            ontology = self._ontology.build_ontology(actor, project_id)

        artifacts = self._ingestion.collect_artifacts(actor, project_id)
        raw_context = "\n\n".join(a.content[:600] for a in artifacts[:5]) or project.description

        eval_cases = list(cases) if cases else self._auto_generate_cases(ontology)
        eval_engine_name = engine_override or project.config.eval_engine
        eval_plugin = self._registry.get_eval(eval_engine_name)
        llm_plugin = self._registry.get_llm(project.config.llm_provider)

        report = eval_plugin.run_dual_arm(
            ontology=ontology,
            raw_context=raw_context,
            cases=eval_cases,
            llm_provider=llm_plugin,
            llm_config=project.config.llm_config,
            config=project.config.eval_config,
        )
        self._repo.create_eval_run(
            EvalRunRecord(
                id=f"evl-{uuid.uuid4().hex[:12]}",
                project_id=project_id,
                eval_engine=report.engine,
                eval_mode="dual_arm",
                metrics={
                    "control_avg_score": report.control_avg_score,
                    "treatment_avg_score": report.treatment_avg_score,
                    "score_delta": report.score_delta,
                    "total_cases": report.total_cases,
                },
                details=report.model_dump(),
            )
        )
        if self._telemetry is not None:
            self._telemetry.record_trace(
                name="eval.dual_arm",
                project_id=project_id,
                user_id=actor.id,
                template_id=project.config.template_id,
                llm_provider=project.config.llm_provider,
                scores=[
                    TraceScore(name="ontology_delta", value=report.score_delta),
                    TraceScore(name="treatment_avg_score", value=report.treatment_avg_score),
                ],
                tags=["eval", "dual_arm", report.engine],
                provider_override=project.config.telemetry_provider,
                telemetry_config=project.config.telemetry_config,
            )
        return report

    def run_retrieval_eval(
        self,
        actor: UserRecord,
        project_id: str,
        cases: Optional[Sequence[RetrievalCase]] = None,
        engine_override: Optional[str] = None,
    ) -> RetrievalReport:
        """Measure Precision@K, Recall@K, and MRR over the project's architecture ontology."""
        AuthService.require_roles(actor, [Role.ADMIN, Role.ARCHITECT])
        project = self._projects.get_project(actor, project_id, include_secrets=True)
        ontology = self._ontology.get_ontology(actor, project_id)
        if not ontology.entities:
            ontology = self._ontology.build_ontology(actor, project_id)

        ret_cases = (
            list(cases)
            if cases
            else [
                RetrievalCase(query=e.name, expected_ids=[e.id], expected_names=[e.name], top_k=5)
                for e in ontology.entities[:5]
            ]
        )
        eval_engine_name = engine_override or project.config.eval_engine
        eval_plugin = self._registry.get_eval(eval_engine_name)
        report = eval_plugin.evaluate_retrieval(
            ontology=ontology,
            cases=ret_cases,
            config=project.config.eval_config,
        )
        self._repo.create_eval_run(
            EvalRunRecord(
                id=f"evl-{uuid.uuid4().hex[:12]}",
                project_id=project_id,
                eval_engine=report.engine,
                eval_mode="retrieval",
                metrics={
                    "precision_at_k": report.precision_at_k,
                    "recall_at_k": report.recall_at_k,
                    "mrr": report.mrr,
                    "total_queries": report.total_queries,
                },
                details=report.model_dump(),
            )
        )
        return report

    def run_standalone_judge(
        self,
        actor: UserRecord,
        project_id: str,
        rows: Sequence[JudgeRow],
        engine_override: Optional[str] = None,
    ) -> JudgeReport:
        """Run standalone judge / re-scorer (NVIDIA auto-ontology-eval compatible)."""
        AuthService.require_roles(actor, [Role.ADMIN, Role.ARCHITECT])
        project = self._projects.get_project(actor, project_id, include_secrets=True)
        eval_engine_name = engine_override or project.config.eval_engine
        eval_plugin = self._registry.get_eval(eval_engine_name)
        llm_plugin = self._registry.get_llm(project.config.llm_provider)

        report = eval_plugin.run_judge(
            rows=rows,
            llm_provider=llm_plugin,
            llm_config=project.config.llm_config,
            config=project.config.eval_config,
        )
        self._repo.create_eval_run(
            EvalRunRecord(
                id=f"evl-{uuid.uuid4().hex[:12]}",
                project_id=project_id,
                eval_engine=report.engine,
                eval_mode="judge",
                metrics={
                    "total_rows": report.total_rows,
                    "pass_count": report.pass_count,
                    "pass_rate": report.pass_rate,
                    "average_score": report.average_score,
                },
                details=report.model_dump(),
            )
        )
        return report

    def judge_csv(
        self,
        csv_path: Path,
        llm_provider_name: str = "mock",
    ) -> JudgeReport:
        """Run standalone CSV judge directly without requiring a project or live DB."""
        plugin = self._registry.get_eval("nvidia_auto_ontology_eval")
        llm = self._registry.get_llm(llm_provider_name)
        if not isinstance(plugin, NvidiaAutoOntologyEvalPlugin):
            raise PluginError("Expected NvidiaAutoOntologyEvalPlugin for CSV judging")
        return plugin.judge_csv_file(
            csv_path=csv_path,
            allowed_roots=self._settings.resolved_allowed_roots(),
            llm_provider=llm,
        )

    def list_eval_runs(self, actor: UserRecord, project_id: str) -> List[EvalRunRecord]:
        self._projects.get_project(actor, project_id)
        return self._repo.list_eval_runs(project_id)

    @staticmethod
    def _auto_generate_cases(ontology: ArchitectureOntology) -> List[EvalBenchmarkCase]:
        cases: List[EvalBenchmarkCase] = []
        for idx, entity in enumerate(ontology.entities[:4], start=1):
            cases.append(
                EvalBenchmarkCase(
                    case_id=f"auto-{idx}",
                    question=f"What is the role and technology of {entity.name}?",
                    expected_entities=[entity.name],
                    expected_terms=[t.term for t in ontology.business_terms[:2]],
                    reference_answer=f"{entity.name} {entity.technology} {entity.description}",
                )
            )
        return cases
