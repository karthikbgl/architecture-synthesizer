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
from archsynth.plugins.analyzers.cfg_builder import ControlFlowGraph, build_entity_cfg
from archsynth.plugins.ontology.nvidia_auto_ontology import NvidiaAutoOntologyPlugin
from archsynth.plugins.registry import PluginRegistry
from archsynth.services.auth_service import AuthService
from archsynth.services.ingestion_service import IngestionService
from archsynth.services.plugin_service import PluginCatalogService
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
        plugin_service: Optional[PluginCatalogService] = None,
    ) -> None:
        self._repo = repo
        self._registry = registry
        self._projects = project_service
        self._ingestion = ingestion_service
        self._plugins = plugin_service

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

        sys_settings = self._plugins.get_system_settings() if self._plugins is not None else None
        if engine_override:
            engine_name = engine_override
        elif self._plugins is not None and self._plugins.ontology_override_active and sys_settings:
            engine_name = sys_settings.default_ontology_engine
        else:
            engine_name = project.config.ontology_engine
        ont_plugin = self._registry.get_ontology(engine_name)
        llm_plugin = self._registry.get_llm(project.config.llm_provider)

        base_rules = sys_settings.ontology_rules.model_dump() if sys_settings else {}
        effective_ont_cfg = {**base_rules, **project.config.ontology_config}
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

    def certify_entities_batch(
        self,
        actor: UserRecord,
        project_id: str,
        entity_ids: List[str],
        certified: bool = True,
    ) -> ArchitectureOntology:
        """Learn stage: certify or uncertify multiple ontology entities in one versioned update."""
        AuthService.require_roles(actor, [Role.ADMIN, Role.ARCHITECT])
        ontology = self.get_ontology(actor, project_id)
        updated = 0
        for eid in entity_ids:
            if ontology.certify_entity(eid, certified=certified):
                updated += 1
        if updated == 0:
            raise NotFoundError("None of the requested ontology entity IDs were found")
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
        """Inspect external Auto-Ontology SDK and remote readiness for a project."""
        project = self._projects.get_project(actor, project_id, include_secrets=True)
        plugin = self._registry.get_ontology("nvidia_auto_ontology")
        if isinstance(plugin, NvidiaAutoOntologyPlugin):
            return plugin.check_readiness(config=project.config.ontology_config)
        return {"sdk_installed": False, "remote_configured": False, "remote_ready": False}

    def _resolve_entity_source(
        self, actor: UserRecord, project_id: str, entity_id: str
    ) -> tuple[ArchitectureOntology, Any, str, str]:
        ontology = self.get_ontology(actor, project_id)
        entity = ontology.entity_map().get(entity_id)
        if entity is None:
            raise NotFoundError(f"Ontology entity {entity_id!r} not found")
        raw_path = str(
            entity.attributes.get("path")
            or (entity.code_evidence[0] if entity.code_evidence else "")
            or (entity.provenance[0] if entity.provenance else "")
        )
        source_path = raw_path.split(":", 1)[0].strip()
        source_content = ""
        if source_path:
            artifacts = self._ingestion.collect_artifacts(actor, project_id)
            for art in artifacts:
                norm = art.title.replace("\\", "/").lstrip("./")
                if (
                    norm == source_path
                    or norm.endswith(f"/{source_path}")
                    or source_path.endswith(f"/{norm}")
                ):
                    source_content = art.content
                    source_path = norm
                    break
        return ontology, entity, source_path, source_content

    def get_entity_cfg(self, actor: UserRecord, project_id: str, entity_id: str) -> ControlFlowGraph:
        """Build an on-demand Control Flow Graph (CFG) for an ontology entity."""
        _ontology, entity, source_path, source_content = self._resolve_entity_source(
            actor, project_id, entity_id
        )
        op = entity.attributes.get("openapi_operation")
        target_symbol = str(op.get("operation_id") or "") if isinstance(op, dict) else None
        return build_entity_cfg(
            entity_id=entity.id,
            entity_name=entity.name,
            source_path=source_path or f"{entity.name}.py",
            source_content=source_content
            or f"def {slugify_id('fn', entity.name).replace('-', '_')}():\n    pass\n",
            target_symbol=target_symbol or None,
        )

    def deep_dive_entity(self, actor: UserRecord, project_id: str, entity_id: str) -> Dict[str, Any]:
        """On-demand deep-dive module analysis combining full source, CFG, and 1-hop callers/callees."""
        project = self._projects.get_project(actor, project_id, include_secrets=True)
        ontology, entity, source_path, source_content = self._resolve_entity_source(
            actor, project_id, entity_id
        )
        cfg = self.get_entity_cfg(actor, project_id, entity_id)
        ent_map = ontology.entity_map()
        callers = sorted(
            {
                ent_map[r.source_id].name
                for r in ontology.relations
                if r.target_id == entity.id and r.source_id in ent_map
            }
        )[:12]
        callees = sorted(
            {
                ent_map[r.target_id].name
                for r in ontology.relations
                if r.source_id == entity.id and r.target_id in ent_map
            }
        )[:12]

        role_desc = entity.description or entity.name
        tech_desc = entity.technology or "generic"
        business_logic = [
            f"Primary role: {role_desc} ({entity.kind.value}, {tech_desc}).",
            (
                f"Control flow: {len(cfg.nodes)} blocks, {cfg.branch_count} branches, "
                f"{cfg.loop_count} loops (complexity {cfg.cyclomatic_complexity})."
            ),
        ]
        state_transitions = [
            f"{e.source} -> {e.target}" + (f" ({e.label})" if e.label else "") for e in cfg.edges[:10]
        ]
        error_handling = (
            [f"Detected {cfg.exception_handlers} exception handler(s) in control flow."]
            if cfg.exception_handlers
            else ["No explicit try/except or catch handlers detected in primary control path."]
        )
        risks = list(cfg.io_in_loop_warnings)
        if cfg.cyclomatic_complexity >= 8:
            risks.append(f"High cyclomatic complexity ({cfg.cyclomatic_complexity}) — consider decomposing.")
        if entity.drift_status.value == "undocumented_reality":
            risks.append("Shadow architecture: present in code but missing from documentation.")
        elif entity.drift_status.value == "documentation_drift":
            risks.append("Documentation drift: documented but missing matching code evidence.")

        summary = (
            f"Deep-dive of {entity.name} ({source_path or 'virtual'}): "
            f"complexity {cfg.cyclomatic_complexity}, {len(callers)} caller(s), {len(callees)} callee(s)."
        )
        llm_provider = self._registry.get_llm(project.config.llm_provider)
        if llm_provider.name != "mock" and source_content:
            prompt = (
                f"Analyze module/endpoint `{entity.name}` ({source_path}).\n"
                f"Callers: {callers}\nCallees: {callees}\n"
                f"CFG Mermaid:\n{cfg.mermaid}\n\n"
                f"Source excerpt:\n{source_content[:3000]}\n\n"
                "Provide a concise 2-sentence architectural deep-dive summary covering business logic, "
                "state transitions, error handling, and risks."
            )
            try:
                llm_summary = llm_provider.complete(
                    prompt=prompt,
                    system_prompt="You are a staff architect performing a CFG-grounded code deep-dive.",
                    config=project.config.llm_config,
                ).strip()
                if llm_summary:
                    summary = llm_summary
            except Exception as exc:
                risks.append(
                    f"LLM deep-dive enrichment unavailable ({type(exc).__name__}); using CFG summary."
                )

        return {
            "entity_id": entity.id,
            "entity_name": entity.name,
            "source_path": source_path,
            "summary": summary,
            "business_logic": business_logic,
            "state_transitions": state_transitions,
            "error_handling": error_handling,
            "risks_and_hotspots": risks,
            "callers": callers,
            "callees": callees,
            "cfg": cfg.model_dump(),
        }
