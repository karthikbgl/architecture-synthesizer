"""Ontology 5-stage lifecycle service (Discover -> Ground -> Validate -> Query -> Learn)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from archsynth.domain.errors import NotFoundError
from archsynth.domain.models import Role, UserRecord
from archsynth.domain.ontology import (
    ArchitectureOntology,
    BusinessTerm,
    OntologyQueryResult,
    OntologyValidationReport,
    slugify_id,
)
from archsynth.plugins.ontology.nvidia_auto_ontology import NvidiaAutoOntologyPlugin
from archsynth.plugins.registry import PluginRegistry
from archsynth.services.auth_service import AuthService
from archsynth.services.ingestion_service import IngestionService
from archsynth.services.project_service import ProjectService
from archsynth.storage.base import Repository


class OntologyService:
    """Manages project ontologies across Native Graph and NVIDIA Auto Ontology engines."""

    def __init__(
        self,
        repo: Repository,
        registry: PluginRegistry,
        project_service: ProjectService,
        ingestion_service: IngestionService,
    ) -> None:
        self._repo = repo
        self._registry = registry
        self._projects = project_service
        self._ingestion = ingestion_service

    def build_ontology(
        self,
        actor: UserRecord,
        project_id: str,
        engine_override: Optional[str] = None,
        read_channels: Optional[List[str]] = None,
        force_rebuild: bool = False,
        code_analyzer: Optional[str] = None,
    ) -> ArchitectureOntology:
        """Execute Discover -> Ground across selected project sources and persist snapshot."""
        AuthService.require_roles(actor, [Role.ADMIN, Role.ARCHITECT])
        project = self._projects.get_project(actor, project_id, include_secrets=True)
        artifacts = self._ingestion.collect_artifacts(actor, project_id, read_channels=read_channels)
        latest = self._repo.get_latest_ontology(project_id)
        # Clean rebuild when force_rebuild is requested or when scoped to specific read channels
        existing = None if (force_rebuild or read_channels or code_analyzer) else latest

        engine_name = engine_override or project.config.ontology_engine
        ont_plugin = self._registry.get_ontology(engine_name)
        llm_plugin = self._registry.get_llm(project.config.llm_provider)

        effective_ont_cfg = dict(project.config.ontology_config)
        if code_analyzer:
            effective_ont_cfg["code_analyzer"] = code_analyzer

        ontology = ont_plugin.discover(
            project_id=project.id,
            project_name=project.name,
            artifacts=artifacts,
            existing=existing,
            llm_provider=llm_plugin,
            llm_config=project.config.llm_config,
            config=effective_ont_cfg,
        )
        if existing is None and latest is not None:
            ontology.version = latest.version + 1
        if force_rebuild:
            ontology.metadata["force_rebuilt"] = True
        if read_channels and isinstance(ontology.metadata.get("read_profile"), dict):
            ontology.metadata["read_profile"]["selected_channels"] = sorted(set(read_channels))
        return self._repo.save_ontology(ontology)

    def get_ontology(self, actor: UserRecord, project_id: str) -> ArchitectureOntology:
        """Return latest persisted ontology or an empty initial graph."""
        project = self._projects.get_project(actor, project_id)
        existing = self._repo.get_latest_ontology(project_id)
        if existing is not None:
            return existing
        return ArchitectureOntology(
            project_id=project.id,
            project_name=project.name,
            description=project.description,
            engine=project.config.ontology_engine,
        )

    def validate_ontology(self, actor: UserRecord, project_id: str) -> OntologyValidationReport:
        project = self._projects.get_project(actor, project_id, include_secrets=True)
        ontology = self.get_ontology(actor, project_id)
        ont_plugin = self._registry.get_ontology(project.config.ontology_engine)
        return ont_plugin.validate(ontology, config=project.config.ontology_config)

    def query_ontology(
        self, actor: UserRecord, project_id: str, question: str, top_k: int = 5
    ) -> OntologyQueryResult:
        project = self._projects.get_project(actor, project_id, include_secrets=True)
        ontology = self.get_ontology(actor, project_id)
        ont_plugin = self._registry.get_ontology(project.config.ontology_engine)
        return ont_plugin.query(
            ontology, question=question, top_k=top_k, config=project.config.ontology_config
        )

    def certify_entity(
        self,
        actor: UserRecord,
        project_id: str,
        entity_id: str,
        certified: bool = True,
    ) -> ArchitectureOntology:
        """Learn stage: record architect certification for an ontology entity."""
        AuthService.require_roles(actor, [Role.ADMIN, Role.ARCHITECT])
        ontology = self.get_ontology(actor, project_id)
        if not ontology.certify_entity(entity_id, certified=certified):
            raise NotFoundError(f"Ontology entity {entity_id!r} not found")
        ontology.version += 1
        return self._repo.save_ontology(ontology)

    def add_business_term(
        self,
        actor: UserRecord,
        project_id: str,
        term: str,
        definition: str,
        certified: bool = True,
    ) -> ArchitectureOntology:
        """Learn stage: add or certify an enterprise business term."""
        AuthService.require_roles(actor, [Role.ADMIN, Role.ARCHITECT])
        project = self._projects.get_project(actor, project_id, include_secrets=True)
        ontology = self.get_ontology(actor, project_id)
        ontology.upsert_term(
            BusinessTerm(
                id=slugify_id("term", term),
                term=term.strip(),
                definition=definition.strip(),
                certified=certified,
                source=f"architect:{actor.email}",
            )
        )
        ont_plugin = self._registry.get_ontology(project.config.ontology_engine)
        ontology = ont_plugin.ground(ontology, config=project.config.ontology_config)
        ontology.version += 1
        return self._repo.save_ontology(ontology)

    def check_nvidia_readiness(self, actor: UserRecord, project_id: str) -> Dict[str, Any]:
        """Inspect NVIDIA Auto Ontology SDK and remote readiness for a project."""
        project = self._projects.get_project(actor, project_id, include_secrets=True)
        plugin = self._registry.get_ontology("nvidia_auto_ontology")
        if isinstance(plugin, NvidiaAutoOntologyPlugin):
            return plugin.check_readiness(config=project.config.ontology_config)
        return {"sdk_installed": False, "remote_configured": False, "remote_ready": False}
