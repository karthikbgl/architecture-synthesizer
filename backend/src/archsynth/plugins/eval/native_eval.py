"""Built-in ontology evaluation module (dual-arm comparative, retrieval metrics, standalone judge)."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Sequence, Set, Type

from pydantic import BaseModel, Field

from archsynth.domain.eval_models import (
    ArmResult,
    DualArmBenchmarkReport,
    EvalBenchmarkCase,
    JudgeReport,
    JudgeRow,
    JudgeRowScore,
    RetrievalCase,
    RetrievalReport,
)
from archsynth.domain.ontology import ArchitectureOntology
from archsynth.plugins.base import LLMProviderPlugin, OntologyEvalPlugin


class NativeEvalConfig(BaseModel):
    """Configuration for ontology evaluation runs."""

    pass_threshold: float = Field(default=0.7, ge=0.0, le=1.0)
    use_llm_judge: bool = Field(
        default=True,
        description="Blend deterministic exact/token scoring with optional LLM judge.",
    )


def _tokenize(text: str) -> Set[str]:
    return {tok for tok in re.findall(r"[a-z0-9_]+", text.lower()) if len(tok) > 1}


def compute_token_f1(expected: str, predicted: str) -> float:
    """Compute token-level F1 overlap between expected and predicted strings."""
    exp_tokens = _tokenize(expected)
    pred_tokens = _tokenize(predicted)
    if not exp_tokens and not pred_tokens:
        return 1.0
    if not exp_tokens or not pred_tokens:
        return 0.0
    overlap = len(exp_tokens & pred_tokens)
    if overlap == 0:
        return 0.0
    precision = overlap / len(pred_tokens)
    recall = overlap / len(exp_tokens)
    return round((2 * precision * recall) / (precision + recall), 4)


def _recall_in_text(targets: Sequence[str], response: str) -> float:
    if not targets:
        return 1.0
    lowered = response.lower()
    hits = sum(1 for item in targets if item.lower() in lowered)
    return round(hits / len(targets), 4)


class NativeOntologyEvalPlugin(OntologyEvalPlugin):
    """Built-in dual-arm, retrieval, and standalone judge evaluator."""

    name = "native_eval"
    display_name = "Native Ontology Evaluator"
    description = (
        "Evaluates ontology grounding via dual-arm benchmarks, retrieval metrics, and standalone judge."
    )
    config_model: Type[BaseModel] = NativeEvalConfig

    def run_dual_arm(
        self,
        ontology: ArchitectureOntology,
        raw_context: str,
        cases: Sequence[EvalBenchmarkCase],
        llm_provider: LLMProviderPlugin,
        llm_config: Optional[Dict[str, Any]] = None,
        config: Optional[Dict[str, Any]] = None,
    ) -> DualArmBenchmarkReport:
        results: List[ArmResult] = []
        control_scores: List[float] = []
        treatment_scores: List[float] = []
        control_exact = 0
        treatment_exact = 0

        for case in cases:
            # Control Arm: raw ungrounded source context only
            control_prompt = f"Context:\n{raw_context[:2000]}\n\nQuestion: {case.question}\nAnswer concisely."
            ctrl_resp = llm_provider.complete(prompt=control_prompt, config=llm_config)
            ctrl_res = self._score_arm(case, "control", ctrl_resp)
            results.append(ctrl_res)
            control_scores.append(ctrl_res.composite_score)
            control_exact += int(ctrl_res.exact_match)

            # Treatment Arm: ontology-grounded prompt with certified definitions & relations
            q_result = ontology.query(case.question, top_k=8)
            grounded_lines = [
                f"Entity: {e.name} ({e.kind.value}, tech={e.technology}) - {e.description}"
                for e in (q_result.matched_entities or ontology.entities[:8])
            ]
            grounded_lines.extend(
                f"Term: {t.term} (certified={t.certified}) Definition: {t.definition}"
                for t in (q_result.matched_terms or ontology.business_terms[:8])
            )
            grounded_lines.extend(
                f"Relation: {r.source_id} --{r.predicate.value}--> {r.target_id}"
                for r in (q_result.matched_relations or ontology.relations[:8])
            )
            treatment_prompt = (
                "Grounded Architecture Ontology:\n"
                + "\n".join(grounded_lines)
                + f"\n\nQuestion: {case.question}\nAnswer using certified ontology facts."
            )
            treat_resp = llm_provider.complete(prompt=treatment_prompt, config=llm_config)
            treat_res = self._score_arm(case, "treatment", treat_resp)
            results.append(treat_res)
            treatment_scores.append(treat_res.composite_score)
            treatment_exact += int(treat_res.exact_match)

        n = max(len(cases), 1)
        ctrl_avg = round(sum(control_scores) / n, 4) if cases else 0.0
        treat_avg = round(sum(treatment_scores) / n, 4) if cases else 0.0
        return DualArmBenchmarkReport(
            engine=self.name,
            total_cases=len(cases),
            control_avg_score=ctrl_avg,
            treatment_avg_score=treat_avg,
            score_delta=round(treat_avg - ctrl_avg, 4),
            control_exact_rate=round(control_exact / n, 4) if cases else 0.0,
            treatment_exact_rate=round(treatment_exact / n, 4) if cases else 0.0,
            results=results,
        )

    def evaluate_retrieval(
        self,
        ontology: ArchitectureOntology,
        cases: Sequence[RetrievalCase],
        config: Optional[Dict[str, Any]] = None,
    ) -> RetrievalReport:
        precisions: List[float] = []
        recalls: List[float] = []
        mrrs: List[float] = []
        per_query: List[Dict[str, Any]] = []

        for case in cases:
            res = ontology.query(case.query, top_k=case.top_k)
            retrieved_ids = [e.id for e in res.matched_entities] + [t.id for t in res.matched_terms]
            retrieved_names = [e.name.lower() for e in res.matched_entities] + [
                t.term.lower() for t in res.matched_terms
            ]
            expected_set = {x.lower() for x in [*case.expected_ids, *case.expected_names]}

            hits = 0
            first_rank: Optional[int] = None
            for idx, (rid, rname) in enumerate(zip(retrieved_ids, retrieved_names), start=1):
                if rid.lower() in expected_set or any(exp in rname for exp in expected_set):
                    hits += 1
                    if first_rank is None:
                        first_rank = idx

            denom_k = max(len(retrieved_ids), 1)
            denom_exp = max(len(expected_set), 1)
            precision = round(hits / denom_k, 4) if retrieved_ids else 0.0
            recall = round(min(hits, len(expected_set)) / denom_exp, 4) if expected_set else 1.0
            rr = round(1.0 / first_rank, 4) if first_rank else 0.0

            precisions.append(precision)
            recalls.append(recall)
            mrrs.append(rr)
            per_query.append(
                {
                    "query": case.query,
                    "precision_at_k": precision,
                    "recall_at_k": recall,
                    "reciprocal_rank": rr,
                    "retrieved": retrieved_ids,
                }
            )

        n = max(len(cases), 1)
        return RetrievalReport(
            engine=self.name,
            total_queries=len(cases),
            precision_at_k=round(sum(precisions) / n, 4) if cases else 0.0,
            recall_at_k=round(sum(recalls) / n, 4) if cases else 0.0,
            mrr=round(sum(mrrs) / n, 4) if cases else 0.0,
            per_query=per_query,
        )

    def run_judge(
        self,
        rows: Sequence[JudgeRow],
        llm_provider: Optional[LLMProviderPlugin] = None,
        llm_config: Optional[Dict[str, Any]] = None,
        config: Optional[Dict[str, Any]] = None,
    ) -> JudgeReport:
        cfg = NativeEvalConfig.model_validate(config or {})
        scores: List[JudgeRowScore] = []

        for row in rows:
            det_match = row.expected.strip().lower() == row.predicted.strip().lower()
            tok_f1 = compute_token_f1(row.expected, row.predicted)
            llm_score = tok_f1
            rationale = "Deterministic execution/string & token F1 match"

            if cfg.use_llm_judge and llm_provider is not None:
                raw = llm_provider.complete(
                    prompt=(
                        f"Question: {row.question}\nExpected: {row.expected}\n"
                        f"Predicted: {row.predicted}\nReturn JSON {{score: float 0..1, rationale: str}}."
                    ),
                    system_prompt="You are a strict semantic evaluation judge. Return JSON score.",
                    config=llm_config,
                )
                parsed = self._parse_judge_json(raw)
                if parsed is not None:
                    llm_score = max(0.0, min(1.0, float(parsed.get("score", tok_f1))))
                    rationale = str(parsed.get("rationale", rationale))

            final_score = 1.0 if det_match else round(0.6 * tok_f1 + 0.4 * llm_score, 4)
            verdict = (
                "pass" if final_score >= cfg.pass_threshold else ("partial" if final_score >= 0.4 else "fail")
            )
            scores.append(
                JudgeRowScore(
                    case_id=row.case_id,
                    arm=row.arm,
                    deterministic_match=det_match,
                    token_f1=tok_f1,
                    llm_score=round(llm_score, 4),
                    final_score=final_score,
                    verdict=verdict,
                    rationale=rationale,
                )
            )

        total = len(scores)
        passes = sum(1 for s in scores if s.verdict == "pass")
        avg = round(sum(s.final_score for s in scores) / total, 4) if total else 0.0
        return JudgeReport(
            engine=self.name,
            total_rows=total,
            pass_count=passes,
            pass_rate=round(passes / total, 4) if total else 0.0,
            average_score=avg,
            scores=scores,
        )

    @staticmethod
    def _score_arm(case: EvalBenchmarkCase, arm: str, response: str) -> ArmResult:
        ent_rec = _recall_in_text(case.expected_entities, response)
        term_rec = _recall_in_text(case.expected_terms, response)
        ref_f1 = (
            compute_token_f1(case.reference_answer, response)
            if case.reference_answer
            else round((ent_rec + term_rec) / 2, 4)
        )
        exact = bool(ent_rec == 1.0 and term_rec == 1.0)
        composite = round(0.45 * ent_rec + 0.35 * term_rec + 0.20 * ref_f1, 4)
        return ArmResult(
            case_id=case.case_id,
            arm=arm,
            response=response,
            entity_recall=ent_rec,
            term_recall=term_rec,
            exact_match=exact,
            composite_score=composite,
        )

    @staticmethod
    def _parse_judge_json(raw: str) -> Optional[Dict[str, Any]]:
        try:
            loaded = json.loads(raw)
            return loaded if isinstance(loaded, dict) else None
        except json.JSONDecodeError:
            return None
