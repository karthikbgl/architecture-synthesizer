"""LangGraph/LangChain Project Template management & one-click project spin-off service."""

from __future__ import annotations

import uuid
from typing import Any, Dict, List, Optional

from archsynth.domain.errors import AuthorizationError, NotFoundError
from archsynth.domain.models import ProjectConfig, ProjectRecord, Role, UserRecord
from archsynth.domain.templates import ProjectTemplateRecord, WorkflowNodeSpec, builtin_templates
from archsynth.plugins.registry import PluginRegistry
from archsynth.services.audit_service import AuditService
from archsynth.services.auth_service import AuthService
from archsynth.services.plugin_service import PluginCatalogService
from archsynth.services.project_service import ProjectService
from archsynth.services.secret_service import SecretService
from archsynth.services.source_service import SourceService
from archsynth.storage.base import Repository


class TemplateService:
    """Manages reusable LangGraph/LangChain templates and spins off configured projects."""

    def __init__(
        self,
        repo: Repository,
        registry: PluginRegistry,
        plugins: PluginCatalogService,
        projects: ProjectService,
        sources: SourceService,
        secrets: SecretService,
        audit: AuditService,
    ) -> None:
        self._repo = repo
        self._registry = registry
        self._plugins = plugins
        self._projects = projects
        self._sources = sources
        self._secrets = secrets
        self._audit = audit
        self._seed_builtins()

    def _seed_builtins(self) -> None:
        for tpl in builtin_templates():
            if self._repo.get_template(tpl.id) is None:
                enc = self._secrets.encrypt_config(tpl.default_config.model_dump())
                self._repo.save_template(tpl, enc)

    def _hydrate(
        self, tpl: ProjectTemplateRecord, encrypted_cfg: str, mask: bool = True
    ) -> ProjectTemplateRecord:
        raw = self._secrets.decrypt_config(encrypted_cfg, mask=mask)
        tpl.default_config = ProjectConfig.model_validate(raw)
        return tpl

    def list_templates(self) -> List[ProjectTemplateRecord]:
        return [self._hydrate(tpl, enc, mask=True) for tpl, enc in self._repo.list_templates()]

    def get_template(self, template_id: str, include_secrets: bool = False) -> ProjectTemplateRecord:
        record = self._repo.get_template(template_id)
        if record is None:
            raise NotFoundError(f"Project template {template_id!r} not found")
        tpl, enc = record
        return self._hydrate(tpl, enc, mask=not include_secrets)

    def create_template(
        self,
        actor: UserRecord,
        name: str,
        description: str,
        orchestrator: str,
        default_config: ProjectConfig,
        system_prompt: str = "",
        workflow_nodes: Optional[List[WorkflowNodeSpec]] = None,
        tags: Optional[List[str]] = None,
        default_sources: Optional[List[Dict[str, Any]]] = None,
    ) -> ProjectTemplateRecord:
        AuthService.require_roles(actor, [Role.ADMIN, Role.ARCHITECT])
        self._registry.get_workflow(orchestrator)
        validated_cfg = self._plugins.validate_project_config(default_config)

        tpl_id = f"tpl-{uuid.uuid4().hex[:10]}"
        validated_cfg.template_id = tpl_id
        nodes = workflow_nodes or [
            WorkflowNodeSpec(id="ingest", stage="ingest", next_node="discover"),
            WorkflowNodeSpec(id="discover", stage="discover_ontology", next_node="render"),
            WorkflowNodeSpec(id="render", stage="render", next_node="validate"),
            WorkflowNodeSpec(id="validate", stage="validate", next_node=None),
        ]
        tpl = ProjectTemplateRecord(
            id=tpl_id,
            name=name.strip(),
            description=description.strip(),
            orchestrator=orchestrator,
            tags=list(tags or [orchestrator, validated_cfg.output_target]),
            system_prompt=system_prompt.strip()
            or "You are an enterprise architect synthesizing verified architecture specifications.",
            workflow_nodes=nodes,
            default_config=validated_cfg,
            default_sources=list(default_sources or []),
            is_builtin=False,
            created_by=actor.email,
        )
        enc = self._secrets.encrypt_config(validated_cfg.model_dump())
        saved = self._repo.save_template(tpl, enc)
        self._audit.record(
            action="template.create",
            actor_id=actor.id,
            actor_email=actor.email,
            resource_type="template",
            resource_id=saved.id,
            details={"name": saved.name, "orchestrator": orchestrator},
        )
        return self._hydrate(saved, enc, mask=True)

    def delete_template(self, actor: UserRecord, template_id: str) -> None:
        AuthService.require_roles(actor, [Role.ADMIN, Role.ARCHITECT])
        tpl = self.get_template(template_id)
        if tpl.is_builtin:
            raise AuthorizationError("Built-in system templates cannot be deleted")
        if not self._repo.delete_template(template_id):
            raise NotFoundError(f"Project template {template_id!r} not found")

    def spin_off_project(
        self,
        actor: UserRecord,
        template_id: str,
        name: str,
        description: str = "",
        config_overrides: Optional[Dict[str, Any]] = None,
    ) -> ProjectRecord:
        """Spin off a brand-new, fully configured project directly from a template."""
        AuthService.require_roles(actor, [Role.ADMIN, Role.ARCHITECT])
        tpl = self.get_template(template_id, include_secrets=True)
        merged_cfg = tpl.default_config.model_dump()
        if config_overrides:
            for key, value in config_overrides.items():
                if value is not None:
                    merged_cfg[key] = value
        merged_cfg["template_id"] = tpl.id

        project = self._projects.create_project(
            actor=actor,
            name=name,
            description=description or f"Spun off from template '{tpl.name}' ({tpl.orchestrator})",
            config=ProjectConfig.model_validate(merged_cfg),
        )
        for src in tpl.default_sources:
            if src.get("plugin_name"):
                self._sources.attach_source(
                    actor=actor,
                    project_id=project.id,
                    plugin_name=str(src["plugin_name"]),
                    label=str(src.get("label") or src["plugin_name"]),
                    config=dict(src.get("config") or {}),
                )
        self._audit.record(
            action="template.spin_off",
            actor_id=actor.id,
            actor_email=actor.email,
            resource_type="project",
            resource_id=project.id,
            details={"template_id": tpl.id, "orchestrator": tpl.orchestrator},
        )
        return project
