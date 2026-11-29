"""Ontology 5-stage lifecycle and NVIDIA Auto Ontology readiness endpoints."""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends

from archsynth.api.deps import get_container, get_current_user
from archsynth.api.schemas import (
    AddBusinessTermRequest,
    BatchCertifyEntitiesRequest,
    BuildOntologyRequest,
    CertifyEntityRequest,
    QueryOntologyRequest,
)
from archsynth.container import AppContainer
from archsynth.domain.models import UserRecord
from archsynth.domain.ontology import (
    ArchitectureOntology,
    OntologyQueryResult,
    OntologyValidationReport,
)

router = APIRouter(prefix="/projects/{project_id}/ontology", tags=["ontology"])


@router.get("", response_model=ArchitectureOntology)
def get_ontology(
    project_id: str,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> ArchitectureOntology:
    return container.ontology.get_ontology(current_user, project_id)


@router.post("/build", response_model=ArchitectureOntology)
def build_ontology(
    project_id: str,
    payload: BuildOntologyRequest = BuildOntologyRequest(),
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> ArchitectureOntology:
    return container.ontology.build_ontology(
        current_user, project_id, engine_override=payload.engine_override
    )


@router.get("/validate", response_model=OntologyValidationReport)
def validate_ontology(
    project_id: str,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> OntologyValidationReport:
    return container.ontology.validate_ontology(current_user, project_id)


@router.post("/query", response_model=OntologyQueryResult)
def query_ontology(
    project_id: str,
    payload: QueryOntologyRequest,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> OntologyQueryResult:
    return container.ontology.query_ontology(
        current_user, project_id, question=payload.question, top_k=payload.top_k
    )


@router.post("/entities/certify-batch", response_model=ArchitectureOntology)
def certify_entities_batch(
    project_id: str,
    payload: BatchCertifyEntitiesRequest,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> ArchitectureOntology:
    return container.ontology.certify_entities_batch(
        current_user,
        project_id,
        entity_ids=payload.entity_ids,
        certified=payload.certified,
    )


@router.post("/entities/{entity_id}/certify", response_model=ArchitectureOntology)
def certify_entity(
    project_id: str,
    entity_id: str,
    payload: CertifyEntityRequest = CertifyEntityRequest(),
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> ArchitectureOntology:
    return container.ontology.certify_entity(
        current_user, project_id, entity_id=entity_id, certified=payload.certified
    )


@router.post("/terms", response_model=ArchitectureOntology)
def add_business_term(
    project_id: str,
    payload: AddBusinessTermRequest,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> ArchitectureOntology:
    return container.ontology.add_business_term(
        current_user,
        project_id,
        term=payload.term,
        definition=payload.definition,
        certified=payload.certified,
    )


@router.get("/nvidia/readiness", response_model=Dict[str, Any])
def nvidia_readiness(
    project_id: str,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> Dict[str, Any]:
    return container.ontology.check_nvidia_readiness(current_user, project_id)


@router.get("/entities/{entity_id}/cfg", response_model=Dict[str, Any])
def get_entity_cfg(
    project_id: str,
    entity_id: str,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> Dict[str, Any]:
    return container.ontology.get_entity_cfg(current_user, project_id, entity_id).model_dump()


@router.post("/entities/{entity_id}/deep-dive", response_model=Dict[str, Any])
def deep_dive_entity(
    project_id: str,
    entity_id: str,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> Dict[str, Any]:
    return container.ontology.deep_dive_entity(current_user, project_id, entity_id)
