"""Pluggable input source attachment and secure document/diagram upload endpoints."""

from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile, status

from archsynth.api.deps import get_container, get_current_user
from archsynth.api.schemas import CreateSourceRequest, UpdateSourceRequest
from archsynth.container import AppContainer
from archsynth.domain.models import SourceRecord, UserRecord

router = APIRouter(prefix="/projects/{project_id}/sources", tags=["sources"])


@router.post("", response_model=SourceRecord, status_code=status.HTTP_201_CREATED)
def attach_source(
    project_id: str,
    payload: CreateSourceRequest,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> SourceRecord:
    return container.sources.attach_source(
        actor=current_user,
        project_id=project_id,
        plugin_name=payload.plugin_name,
        label=payload.label,
        config=payload.config,
    )


@router.post("/upload", response_model=SourceRecord, status_code=status.HTTP_201_CREATED)
async def upload_source_file(
    project_id: str,
    file: UploadFile = File(...),
    caption: str = Form(default=""),
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> SourceRecord:
    raw_bytes = await file.read()
    return container.uploads.save_uploaded_file(
        actor=current_user,
        project_id=project_id,
        filename=file.filename or "upload.txt",
        content_bytes=raw_bytes,
        caption=caption,
    )


@router.get("", response_model=List[SourceRecord])
def list_sources(
    project_id: str,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> List[SourceRecord]:
    return container.sources.list_sources(current_user, project_id)


@router.patch("/{source_id}", response_model=SourceRecord)
def update_source(
    project_id: str,
    source_id: str,
    payload: UpdateSourceRequest,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> SourceRecord:
    return container.sources.update_source(
        actor=current_user,
        project_id=project_id,
        source_id=source_id,
        label=payload.label,
        config=payload.config,
    )


@router.delete("/{source_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_source(
    project_id: str,
    source_id: str,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> Response:
    container.sources.delete_source(current_user, project_id, source_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
