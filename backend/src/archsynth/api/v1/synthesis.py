"""Architecture synthesis and C4 / Structurizr / CALM export endpoints."""

from __future__ import annotations

from typing import Any, Dict, List

from fastapi import APIRouter, Depends, status

from archsynth.api.deps import get_container, get_current_user
from archsynth.api.schemas import (
    ChatModifyArtifactRequest,
    PublishArtifactRequest,
    SynthesizeRequest,
    UpdateArtifactRunRequest,
)
from archsynth.container import AppContainer
from archsynth.domain.models import SynthesisRunRecord, UserRecord

router = APIRouter(prefix="/projects/{project_id}/synthesis", tags=["synthesis"])


@router.post("", response_model=SynthesisRunRecord, status_code=status.HTTP_201_CREATED)
def synthesize_project(
    project_id: str,
    payload: SynthesizeRequest = SynthesizeRequest(),
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> SynthesisRunRecord:
    return container.synthesis.synthesize(
        actor=current_user,
        project_id=project_id,
        output_target_override=payload.output_target,
        output_format_override=payload.output_format,
        rebuild_ontology=payload.rebuild_ontology,
        read_channels=payload.read_channels,
        auto_select_target=payload.auto_select_target,
        force_regenerate=payload.force_regenerate,
        architecture_lens=payload.architecture_lens,
        code_analyzer=payload.code_analyzer,
    )


@router.post(
    "/all-lenses",
    response_model=List[SynthesisRunRecord],
    status_code=status.HTTP_201_CREATED,
)
def synthesize_all_lenses(
    project_id: str,
    payload: SynthesizeRequest = SynthesizeRequest(),
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> List[SynthesisRunRecord]:
    return container.synthesis.synthesize_all_lenses(
        actor=current_user,
        project_id=project_id,
        output_target_override=payload.output_target,
        output_format_override=payload.output_format,
        rebuild_ontology=payload.rebuild_ontology,
        read_channels=payload.read_channels,
        auto_select_target=payload.auto_select_target,
        force_regenerate=payload.force_regenerate,
        code_analyzer=payload.code_analyzer,
    )


@router.post("/classify-lenses", response_model=Dict[str, Any])
def classify_lenses(
    project_id: str,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> Dict[str, Any]:
    return container.synthesis.classify_project_lenses(current_user, project_id)


@router.get("/runs", response_model=List[SynthesisRunRecord])
def list_runs(
    project_id: str,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> List[SynthesisRunRecord]:
    return container.synthesis.list_runs(current_user, project_id)


@router.get("/runs/{run_id}", response_model=SynthesisRunRecord)
def get_run(
    project_id: str,
    run_id: str,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> SynthesisRunRecord:
    return container.synthesis.get_run(current_user, project_id, run_id)


@router.patch("/runs/{run_id}", response_model=SynthesisRunRecord)
def update_run_artifacts(
    project_id: str,
    run_id: str,
    payload: UpdateArtifactRunRequest,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> SynthesisRunRecord:
    return container.synthesis.update_run_artifacts(
        actor=current_user,
        project_id=project_id,
        run_id=run_id,
        rendered_output=payload.rendered_output,
        markdown_blueprint=payload.markdown_blueprint,
        mermaid_diagram=payload.mermaid_diagram,
    )


@router.post("/runs/{run_id}/chat-edit")
def chat_modify_artifact(
    project_id: str,
    run_id: str,
    payload: ChatModifyArtifactRequest,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> Dict[str, Any]:
    return container.synthesis.chat_modify_artifact(
        actor=current_user,
        project_id=project_id,
        run_id=run_id,
        instruction=payload.instruction,
        target_section=payload.target_section,
    )


@router.post("/runs/{run_id}/publish", response_model=SynthesisRunRecord)
def publish_run_artifacts(
    project_id: str,
    run_id: str,
    payload: PublishArtifactRequest = PublishArtifactRequest(),
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> SynthesisRunRecord:
    return container.synthesis.publish_run(
        actor=current_user,
        project_id=project_id,
        run_id=run_id,
        provider_override=payload.provider_override,
        storage_config_override=payload.storage_config,
    )
