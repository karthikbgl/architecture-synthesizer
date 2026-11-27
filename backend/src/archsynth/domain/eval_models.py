"""Evaluation DTOs aligned with NVIDIA auto-ontology-eval (dual-arm, retrieval, standalone judge)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class EvalBenchmarkCase(BaseModel):
    """Single architecture or schema benchmark prompt with expected grounded facts."""

    case_id: str
    question: str
    expected_entities: List[str] = Field(default_factory=list)
    expected_terms: List[str] = Field(default_factory=list)
    expected_relations: List[str] = Field(default_factory=list)
    reference_answer: str = ""


class ArmResult(BaseModel):
    """Per-case evaluation score for either control (raw) or treatment (ontology-grounded) arm."""

    case_id: str
    arm: str  # "control" | "treatment"
    response: str
    entity_recall: float = Field(ge=0.0, le=1.0)
    term_recall: float = Field(ge=0.0, le=1.0)
    exact_match: bool = False
    composite_score: float = Field(ge=0.0, le=1.0)


class DualArmBenchmarkReport(BaseModel):
    """Comparative evaluation comparing raw baseline (control) vs. ontology-grounded (treatment)."""

    engine: str
    total_cases: int
    control_avg_score: float
    treatment_avg_score: float
    score_delta: float
    control_exact_rate: float
    treatment_exact_rate: float
    results: List[ArmResult] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class RetrievalCase(BaseModel):
    """Ground-truth retrieval evaluation query."""

    query: str
    expected_ids: List[str] = Field(default_factory=list)
    expected_names: List[str] = Field(default_factory=list)
    top_k: int = Field(default=5, ge=1, le=50)


class RetrievalReport(BaseModel):
    """Aggregate ontology retrieval metrics (Precision@K, Recall@K, MRR)."""

    engine: str
    total_queries: int
    precision_at_k: float
    recall_at_k: float
    mrr: float
    per_query: List[Dict[str, Any]] = Field(default_factory=list)


class JudgeRow(BaseModel):
    """Row input for the standalone judge/re-scorer (CSV/JSON compatible)."""

    case_id: str
    question: str
    expected: str
    predicted: str
    arm: str = "treatment"
    sql_or_artifact_type: str = "architecture"


class JudgeRowScore(BaseModel):
    """Scored result produced by the standalone judge."""

    case_id: str
    arm: str
    deterministic_match: bool
    token_f1: float
    llm_score: float
    final_score: float
    verdict: str  # "pass" | "partial" | "fail"
    rationale: str = ""


class JudgeReport(BaseModel):
    """Aggregate report from the standalone auto-ontology-eval judge/re-scorer."""

    engine: str
    total_rows: int
    pass_count: int
    pass_rate: float
    average_score: float
    scores: List[JudgeRowScore] = Field(default_factory=list)
    source_path: Optional[str] = None
