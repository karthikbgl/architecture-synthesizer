"""Pluggable NVIDIA auto-ontology-eval (ontology_sql_eval) compatible evaluation module."""

from __future__ import annotations

import csv
import importlib.util
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Type

from pydantic import BaseModel, Field

from archsynth.domain.eval_models import (
    DualArmBenchmarkReport,
    EvalBenchmarkCase,
    JudgeReport,
    JudgeRow,
    RetrievalCase,
    RetrievalReport,
)
from archsynth.domain.models import IngestedArtifact
from archsynth.domain.ontology import (
    ArchitectureOntology,
    OntologyEntity,
    OntologyEntityKind,
    slugify_id,
)
from archsynth.plugins.base import LLMProviderPlugin, SkillPlugin
from archsynth.plugins.eval.native_eval import NativeOntologyEvalPlugin
from archsynth.skills.loader import load_builtin_skills
from archsynth.utils.files import ensure_safe_path
from archsynth.utils.map_reduce_pipeline import run_two_stage_map_reduce


class NvidiaAutoOntologyEvalConfig(BaseModel):
    """Configuration for NVIDIA auto-ontology-eval compatible benchmarking and judging."""

    pass_threshold: float = Field(default=0.75, ge=0.0, le=1.0)
    use_llm_judge: bool = Field(default=True)
    eval_workers: int = Field(default=4, ge=1, le=32)
    benchmark_suite: str = Field(
        default="architecture-ontology",
        description="Benchmark profile (architecture-ontology, bird, beaver, wwi).",
    )


def detect_nvidia_eval_package() -> bool:
    """Return True if `ontology_sql_eval` (NVIDIA/auto-ontology-eval) is installed."""
    return importlib.util.find_spec("ontology_sql_eval") is not None


def load_judge_rows_from_csv(csv_path: Path, allowed_roots: Sequence[Path]) -> List[JudgeRow]:
    """Load standalone judge evaluation rows from an NVIDIA auto-ontology-eval style CSV."""
    safe = ensure_safe_path(csv_path, allowed_roots)
    rows: List[JudgeRow] = []
    with safe.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for idx, raw in enumerate(reader, start=1):
            rows.append(
                JudgeRow(
                    case_id=str(raw.get("case_id") or raw.get("id") or f"row-{idx}"),
                    question=str(raw.get("question") or ""),
                    expected=str(raw.get("expected") or raw.get("gold_sql") or ""),
                    predicted=str(raw.get("predicted") or raw.get("pred_sql") or ""),
                    arm=str(raw.get("arm") or "treatment"),
                    sql_or_artifact_type=str(raw.get("artifact_type") or "sql"),
                )
            )
    return rows


class SkillBenchmarkCase(BaseModel):
    """Benchmark case measuring Precision/Recall of skill-driven pattern & domain detection."""

    case_id: str
    project_name: str
    artifacts: List[IngestedArtifact]
    expected_labels: List[str]


class SkillArmMetrics(BaseModel):
    """Precision/Recall/F1 metrics for one benchmark arm (skills disabled vs. enabled)."""

    precision: float
    recall: float
    f1: float
    detected_labels: List[str] = Field(default_factory=list)
    grounded_detections: int = 0
    rejected_detections: int = 0


class SkillBenchmarkCaseResult(BaseModel):
    """Control (no skills) vs. Treatment (skill pack enabled) comparison for one benchmark case."""

    case_id: str
    expected_labels: List[str]
    control: SkillArmMetrics
    treatment: SkillArmMetrics
    f1_delta: float


class SkillBenchmarkReport(BaseModel):
    """Aggregate benchmark report quantifying skill pack lift across cases."""

    engine: str = "nvidia_auto_ontology_eval"
    cases_evaluated: int
    control_macro_f1: float
    treatment_macro_f1: float
    f1_lift: float
    results: List[SkillBenchmarkCaseResult] = Field(default_factory=list)


def _score_skill_labels(
    expected: Sequence[str],
    predicted: Sequence[str],
    grounded: int,
    rejected: int,
) -> SkillArmMetrics:
    exp_set = {lbl.strip().lower() for lbl in expected if lbl.strip()}
    pred_set = {lbl.strip().lower() for lbl in predicted if lbl.strip()}
    true_pos = len(exp_set & pred_set)
    precision = round(true_pos / len(pred_set), 4) if pred_set else 0.0
    recall = round(true_pos / len(exp_set), 4) if exp_set else 0.0
    f1 = round((2 * precision * recall) / (precision + recall), 4) if (precision + recall) else 0.0
    return SkillArmMetrics(
        precision=precision,
        recall=recall,
        f1=f1,
        detected_labels=sorted(pred_set),
        grounded_detections=grounded,
        rejected_detections=rejected,
    )


def _run_skill_arm(
    case: SkillBenchmarkCase,
    llm_provider: LLMProviderPlugin,
    skills: Sequence[SkillPlugin],
    llm_config: Optional[Dict[str, Any]],
) -> SkillArmMetrics:
    root_id = slugify_id("sys", case.project_name)
    ontology = ArchitectureOntology(project_id=case.case_id, project_name=case.project_name)
    ontology.upsert_entity(OntologyEntity(id=root_id, name=case.project_name, kind=OntologyEntityKind.SYSTEM))
    domain_map = run_two_stage_map_reduce(
        project_name=case.project_name,
        artifacts=case.artifacts,
        ontology=ontology,
        root_system_id=root_id,
        llm_provider=llm_provider,
        llm_config=llm_config,
        skills=skills,
    )
    skill_summary = domain_map.get("skills", {})
    labels = list(skill_summary.get("labels", [])) if isinstance(skill_summary, dict) else []
    grounded = int(skill_summary.get("grounded_detections", 0)) if isinstance(skill_summary, dict) else 0
    rejected = int(skill_summary.get("rejected_detections", 0)) if isinstance(skill_summary, dict) else 0
    return _score_skill_labels(case.expected_labels, labels, grounded, rejected)


class NvidiaAutoOntologyEvalPlugin(NativeOntologyEvalPlugin):
    """Implements NVIDIA auto-ontology-eval workflows (dual-arm, retrieval, standalone CSV/JSON judge)."""

    name = "nvidia_auto_ontology_eval"
    display_name = "NVIDIA Auto Ontology Eval"
    description = (
        "NVIDIA/auto-ontology-eval compatible toolkit: dual-arm control vs. ontology-grounded "
        "benchmarking, retrieval evaluation (P@K, R@K, MRR), and standalone CSV/JSON judge re-scorer."
    )
    config_model: Type[BaseModel] = NvidiaAutoOntologyEvalConfig

    def run_dual_arm(
        self,
        ontology: ArchitectureOntology,
        raw_context: str,
        cases: Sequence[EvalBenchmarkCase],
        llm_provider: LLMProviderPlugin,
        llm_config: Optional[Dict[str, Any]] = None,
        config: Optional[Dict[str, Any]] = None,
    ) -> DualArmBenchmarkReport:
        cfg = NvidiaAutoOntologyEvalConfig.model_validate(config or {})
        report = super().run_dual_arm(
            ontology=ontology,
            raw_context=raw_context,
            cases=cases,
            llm_provider=llm_provider,
            llm_config=llm_config,
            config={"pass_threshold": cfg.pass_threshold, "use_llm_judge": cfg.use_llm_judge},
        )
        report.engine = self.name
        report.metadata.update(
            {
                "nvidia_eval_package_installed": detect_nvidia_eval_package(),
                "benchmark_suite": cfg.benchmark_suite,
                "eval_workers": cfg.eval_workers,
                "arms": ["control:schema_or_raw_only", "treatment:ontology_grounded"],
            }
        )
        return report

    def evaluate_retrieval(
        self,
        ontology: ArchitectureOntology,
        cases: Sequence[RetrievalCase],
        config: Optional[Dict[str, Any]] = None,
    ) -> RetrievalReport:
        report = super().evaluate_retrieval(ontology=ontology, cases=cases, config=config)
        report.engine = self.name
        return report

    def run_judge(
        self,
        rows: Sequence[JudgeRow],
        llm_provider: Optional[LLMProviderPlugin] = None,
        llm_config: Optional[Dict[str, Any]] = None,
        config: Optional[Dict[str, Any]] = None,
    ) -> JudgeReport:
        cfg = NvidiaAutoOntologyEvalConfig.model_validate(config or {})
        report = super().run_judge(
            rows=rows,
            llm_provider=llm_provider,
            llm_config=llm_config,
            config={"pass_threshold": cfg.pass_threshold, "use_llm_judge": cfg.use_llm_judge},
        )
        report.engine = self.name
        return report

    def judge_csv_file(
        self,
        csv_path: Path,
        allowed_roots: Sequence[Path],
        llm_provider: Optional[LLMProviderPlugin] = None,
        llm_config: Optional[Dict[str, Any]] = None,
        config: Optional[Dict[str, Any]] = None,
    ) -> JudgeReport:
        """Standalone CSV re-scorer (mirrors `python -m ontology_sql_eval.judge.main`)."""
        rows = load_judge_rows_from_csv(csv_path, allowed_roots)
        report = self.run_judge(rows=rows, llm_provider=llm_provider, llm_config=llm_config, config=config)
        report.source_path = str(csv_path)
        return report

    def evaluate_skill_pack(
        self,
        cases: Sequence[SkillBenchmarkCase],
        llm_provider: LLMProviderPlugin,
        skills: Optional[Sequence[SkillPlugin]] = None,
        llm_config: Optional[Dict[str, Any]] = None,
    ) -> SkillBenchmarkReport:
        """Benchmark Precision/Recall/F1 of pattern & domain detection with vs. without skills."""
        active_skills = list(skills) if skills is not None else load_builtin_skills()
        results: List[SkillBenchmarkCaseResult] = []
        for case in cases:
            control = _run_skill_arm(case, llm_provider, skills=(), llm_config=llm_config)
            treatment = _run_skill_arm(case, llm_provider, skills=active_skills, llm_config=llm_config)
            results.append(
                SkillBenchmarkCaseResult(
                    case_id=case.case_id,
                    expected_labels=case.expected_labels,
                    control=control,
                    treatment=treatment,
                    f1_delta=round(treatment.f1 - control.f1, 4),
                )
            )
        count = len(results)
        ctrl_f1 = round(sum(r.control.f1 for r in results) / count, 4) if count else 0.0
        treat_f1 = round(sum(r.treatment.f1 for r in results) / count, 4) if count else 0.0
        return SkillBenchmarkReport(
            engine=self.name,
            cases_evaluated=count,
            control_macro_f1=ctrl_f1,
            treatment_macro_f1=treat_f1,
            f1_lift=round(treat_f1 - ctrl_f1, 4),
            results=results,
        )
