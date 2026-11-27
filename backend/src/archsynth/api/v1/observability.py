"""Langfuse observability dashboard and trace listing endpoints."""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends

from archsynth.api.deps import get_container, get_current_user
from archsynth.container import AppContainer
from archsynth.domain.models import UserRecord
from archsynth.domain.templates import ObservabilityDashboard, TraceRecord

router = APIRouter(prefix="/observability", tags=["observability"])


@router.get("/dashboard", response_model=ObservabilityDashboard)
def get_dashboard(
    project_id: Optional[str] = None,
    limit: int = 50,
    _current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> ObservabilityDashboard:
    return container.telemetry.get_dashboard(project_id=project_id, limit=limit)


@router.get("/traces", response_model=List[TraceRecord])
def list_traces(
    project_id: Optional[str] = None,
    limit: int = 100,
    _current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> List[TraceRecord]:
    return container.telemetry.list_traces(project_id=project_id, limit=limit)
