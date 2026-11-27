"""Ontology evaluation endpoints (Dual-Arm Benchmark, Retrieval, Standalone Judge)."""

from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends

from archsynth.api.deps import get_container, get_current_user
from archsynth.api.schemas import (
    RunDualArmEvalRequest,
    RunJudgeEvalRequest,
    RunRetrievalEvalRequest,
)
from archsynth.container import AppContainer
from archsynth.domain.eval_models import DualArmBenchmarkReport, JudgeReport, RetrievalReport
from archsynth.domain.models import EvalRunRecord, UserRecord

router = APIRouter(prefix="/projects/{project_id}/eval", tags=["eval"])


@router.post("/dual-arm", response_model=DualArmBenchmarkReport)
def run_dual_arm(
    project_id: str,
    payload: RunDualArmEvalRequest = RunDualArmEvalRequest(),
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> DualArmBenchmarkReport:
    return container.evals.run_dual_arm_benchmark(
        current_user,
        project_id,
        cases=payload.cases,
        engine_override=payload.engine_override,
    )


@router.post("/retrieval", response_model=RetrievalReport)
def run_retrieval(
    project_id: str,
    payload: RunRetrievalEvalRequest = RunRetrievalEvalRequest(),
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> RetrievalReport:
    return container.evals.run_retrieval_eval(
        current_user,
        project_id,
        cases=payload.cases,
        engine_override=payload.engine_override,
    )


@router.post("/judge", response_model=JudgeReport)
def run_judge(
    project_id: str,
    payload: RunJudgeEvalRequest,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> JudgeReport:
    return container.evals.run_standalone_judge(
        current_user,
        project_id,
        rows=payload.rows,
        engine_override=payload.engine_override,
    )


@router.get("/runs", response_model=List[EvalRunRecord])
def list_eval_runs(
    project_id: str,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> List[EvalRunRecord]:
    return container.evals.list_eval_runs(current_user, project_id)
