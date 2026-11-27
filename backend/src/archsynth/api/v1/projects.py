"""Project CRUD and per-project plug-and-play configuration endpoints."""

from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, Response, status

from archsynth.api.deps import get_container, get_current_user
from archsynth.api.schemas import CreateProjectRequest, UpdateProjectRequest
from archsynth.container import AppContainer
from archsynth.domain.models import ProjectRecord, UserRecord

router = APIRouter(prefix="/projects", tags=["projects"])


@router.post("", response_model=ProjectRecord, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: CreateProjectRequest,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> ProjectRecord:
    return container.projects.create_project(
        actor=current_user,
        name=payload.name,
        description=payload.description,
        config=payload.config,
    )


@router.get("", response_model=List[ProjectRecord])
def list_projects(
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> List[ProjectRecord]:
    return container.projects.list_projects(current_user)


@router.get("/{project_id}", response_model=ProjectRecord)
def get_project(
    project_id: str,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> ProjectRecord:
    return container.projects.get_project(current_user, project_id)


@router.patch("/{project_id}", response_model=ProjectRecord)
def update_project(
    project_id: str,
    payload: UpdateProjectRequest,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> ProjectRecord:
    return container.projects.update_project(
        actor=current_user,
        project_id=project_id,
        name=payload.name,
        description=payload.description,
        config=payload.config,
    )


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project_id: str,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> Response:
    container.projects.delete_project(current_user, project_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
