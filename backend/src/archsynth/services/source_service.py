"""Pluggable input source attachment and artifact collection service."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from archsynth.config import Settings
from archsynth.domain.errors import NotFoundError
from archsynth.domain.models import IngestedArtifact, Role, SourceRecord, UserRecord
from archsynth.plugins.base import PluginCategory
from archsynth.plugins.registry import PluginRegistry
from archsynth.services.audit_service import AuditService
from archsynth.services.auth_service import AuthService
from archsynth.services.plugin_service import PluginCatalogService
from archsynth.services.project_service import ProjectService
from archsynth.services.secret_service import SecretService
from archsynth.storage.base import Repository
from archsynth.utils.http import SafeHttpClient
from archsynth.utils.read_profile import infer_read_method, normalize_read_channel


class SourceService:
    """Manages project input connectors (GitHub, GitLab, Confluence, local folder, docs, diagrams)."""

    def __init__(
        self,
        repo: Repository,
        registry: PluginRegistry,
        plugins: PluginCatalogService,
        projects: ProjectService,
        secrets: SecretService,
        audit: AuditService,
        settings: Settings,
        http_client: SafeHttpClient,
    ) -> None:
        self._repo = repo
        self._registry = registry
        self._plugins = plugins
        self._projects = projects
        self._secrets = secrets
        self._audit = audit
        self._settings = settings
        self._http = http_client

    def attach_source(
        self,
        actor: UserRecord,
        project_id: str,
        plugin_name: str,
        label: str,
        config: Dict[str, Any],
    ) -> SourceRecord:
        AuthService.require_roles(actor, [Role.ADMIN, Role.ARCHITECT])
        self._projects.get_project(actor, project_id)
        validated = self._plugins.validate_plugin_config(PluginCategory.SOURCES, plugin_name, config)
        plugin = self._registry.get_source(plugin_name)
        source = SourceRecord(
            id=f"src-{uuid.uuid4().hex[:12]}",
            project_id=project_id,
            plugin_name=plugin_name,
            label=label.strip() or plugin.display_name,
            config=self._secrets.mask(validated),
        )
        encrypted = self._secrets.encrypt_config(validated)
        created = self._repo.create_source(source, encrypted)
        self._audit.record(
            action="source.attach",
            actor_id=actor.id,
            actor_email=actor.email,
            resource_type="source",
            resource_id=created.id,
            details={"project_id": project_id, "plugin_name": plugin_name},
        )
        return created

    def list_sources(
        self, actor: UserRecord, project_id: str, include_secrets: bool = False
    ) -> List[SourceRecord]:
        self._projects.get_project(actor, project_id)
        rows = self._repo.list_sources(project_id)
        results: List[SourceRecord] = []
        for src, enc in rows:
            src.config = self._secrets.decrypt_config(enc, mask=not include_secrets)
            results.append(src)
        return results

    def update_source(
        self,
        actor: UserRecord,
        project_id: str,
        source_id: str,
        label: Optional[str] = None,
        config: Optional[Dict[str, Any]] = None,
    ) -> SourceRecord:
        AuthService.require_roles(actor, [Role.ADMIN, Role.ARCHITECT])
        self._projects.get_project(actor, project_id)
        existing_rows = self._repo.list_sources(project_id)
        match = next(((s, enc) for s, enc in existing_rows if s.id == source_id), None)
        if match is None:
            raise NotFoundError(f"Source {source_id!r} not found")
        existing_src, existing_enc = match
        previous_cfg = self._secrets.decrypt_config(existing_enc, mask=False)
        merged_cfg = (
            self._secrets.merge_preserving_masked(previous_cfg, config)
            if config is not None
            else previous_cfg
        )
        validated = self._plugins.validate_plugin_config(
            PluginCategory.SOURCES, existing_src.plugin_name, merged_cfg
        )
        next_label = label.strip() if label is not None and label.strip() else existing_src.label
        encrypted = self._secrets.encrypt_config(validated)
        updated = self._repo.update_source(project_id, source_id, next_label, encrypted)
        if updated is None:  # pragma: no cover
            raise NotFoundError(f"Source {source_id!r} not found")
        updated.config = self._secrets.mask(validated)
        self._audit.record(
            action="source.update",
            actor_id=actor.id,
            actor_email=actor.email,
            resource_type="source",
            resource_id=source_id,
            details={"project_id": project_id, "plugin_name": existing_src.plugin_name},
        )
        return updated

    def delete_source(self, actor: UserRecord, project_id: str, source_id: str) -> None:
        AuthService.require_roles(actor, [Role.ADMIN, Role.ARCHITECT])
        self._projects.get_project(actor, project_id)
        if not self._repo.delete_source(project_id, source_id):
            raise NotFoundError(f"Source {source_id!r} not found")
        self._audit.record(
            action="source.delete",
            actor_id=actor.id,
            actor_email=actor.email,
            resource_type="source",
            resource_id=source_id,
            details={"project_id": project_id},
        )

    def collect_artifacts(
        self,
        actor: UserRecord,
        project_id: str,
        read_channels: Optional[List[str]] = None,
    ) -> List[IngestedArtifact]:
        """Run attached SourcePlugins + chat history, tag read methods, and optionally filter channels."""
        sources = self.list_sources(actor, project_id, include_secrets=True)
        chat_messages = self._repo.list_chat_messages(project_id)
        allowed_roots = [
            *self._settings.resolved_allowed_roots(),
            Path(self._settings.upload_dir).resolve(),
        ]
        context: Dict[str, Any] = {
            "chat_messages": chat_messages,
            "allowed_local_roots": allowed_roots,
            "http_client": self._http,
        }

        artifacts: List[IngestedArtifact] = []
        has_conv_source = False
        for src in sources:
            if src.plugin_name == "conversational":
                has_conv_source = True
            plugin = self._registry.get_source(src.plugin_name)
            ingested = plugin.ingest(source_id=src.id, config=src.config, context=context)
            for item in ingested:
                item.metadata.setdefault("source_label", src.label)
                item.metadata.setdefault("source_plugin", src.plugin_name)
            artifacts.extend(ingested)

        if chat_messages and not has_conv_source:
            conv_plugin = self._registry.get_source("conversational")
            artifacts.extend(conv_plugin.ingest(source_id="src-chat-auto", config={}, context=context))

        allowed_channels = {normalize_read_channel(ch) for ch in read_channels} if read_channels else None
        enriched: List[IngestedArtifact] = []
        for art in artifacts:
            channel = normalize_read_channel(art.artifact_type)
            art.metadata["read_channel"] = channel
            art.metadata["read_method"] = infer_read_method(art)
            if allowed_channels is None or channel in allowed_channels:
                enriched.append(art)

        # Gate 1 (Ingestion Guardrails): PII/secret redaction, malicious payload strip, RBAC tagging
        project = self._projects.get_project(actor, project_id, include_secrets=True)
        guardrail = self._registry.get_guardrail(project.config.guardrail_provider)
        guarded, gate1 = guardrail.gate1_ingestion(
            enriched,
            actor_role=actor.role.value,
            cfg=project.config.guardrails,
            provider_config=project.config.guardrail_config,
        )
        for art in guarded:
            art.metadata["guardrail_gate1"] = {
                "provider": gate1.provider,
                "action": gate1.action,
                "redaction_count": len(gate1.redactions),
            }
        return guarded
