"""LangGraph/LangChain Project Template & direct project spin-off endpoints."""

from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, Response, status

from archsynth.api.deps import get_container, get_current_user
from archsynth.api.schemas import CreateTemplateRequest, SpinOffProjectRequest
from archsynth.container import AppContainer
from archsynth.domain.models import ProjectRecord, UserRecord
from archsynth.domain.templates import ProjectTemplateRecord

router = APIRouter(prefix="/templates", tags=["templates"])


@router.get("", response_model=List[ProjectTemplateRecord])
def list_templates(
    _current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> List[ProjectTemplateRecord]:
    return container.templates.list_templates()


@router.get("/{template_id}", response_model=ProjectTemplateRecord)
def get_template(
    template_id: str,
    _current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> ProjectTemplateRecord:
    return container.templates.get_template(template_id)


@router.post("", response_model=ProjectTemplateRecord, status_code=status.HTTP_201_CREATED)
def create_template(
    payload: CreateTemplateRequest,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> ProjectTemplateRecord:
    return container.templates.create_template(
        actor=current_user,
        name=payload.name,
        description=payload.description,
        orchestrator=payload.orchestrator,
        default_config=payload.default_config,
        system_prompt=payload.system_prompt,
        workflow_nodes=payload.workflow_nodes,
        tags=payload.tags,
        default_sources=payload.default_sources,
    )


@router.delete("/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_template(
    template_id: str,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> Response:
    container.templates.delete_template(current_user, template_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{template_id}/spin-off",
    response_model=ProjectRecord,
    status_code=status.HTTP_201_CREATED,
)
def spin_off_project(
    template_id: str,
    payload: SpinOffProjectRequest,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> ProjectRecord:
    overrides = payload.model_dump(exclude={"name", "description"}, exclude_none=True)
    return container.templates.spin_off_project(
        actor=current_user,
        template_id=template_id,
        name=payload.name,
        description=payload.description,
        config_overrides=overrides,
    )
