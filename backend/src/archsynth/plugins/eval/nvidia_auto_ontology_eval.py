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
from archsynth.domain.ontology import ArchitectureOntology
from archsynth.plugins.base import LLMProviderPlugin
from archsynth.plugins.eval.native_eval import NativeOntologyEvalPlugin
from archsynth.utils.files import ensure_safe_path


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
