"""Application dependency container wiring all modular services identically for API, CLI, and tests."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from archsynth.config import Settings, get_settings
from archsynth.plugins.registry import PluginRegistry, build_default_registry
from archsynth.services.audit_service import AuditService
from archsynth.services.auth_service import AuthService
from archsynth.services.conversation_service import ConversationService
from archsynth.services.eval_service import EvalService
from archsynth.services.health_service import HealthService
from archsynth.services.ingestion_service import IngestionService
from archsynth.services.ontology_service import OntologyService
from archsynth.services.plugin_service import PluginCatalogService
from archsynth.services.project_service import ProjectService
from archsynth.services.secret_service import SecretService
from archsynth.services.source_service import SourceService
from archsynth.services.synthesis_service import SynthesisService
from archsynth.services.telemetry_service import TelemetryService
from archsynth.services.template_service import TemplateService
from archsynth.services.upload_service import UploadService
from archsynth.storage.sql_repository import SqlRepository
from archsynth.utils.crypto import SecretCipher
from archsynth.utils.http import SafeHttpClient
from archsynth.utils.logging import configure_logging


@dataclass
class AppContainer:
    """Wires all single-responsibility services and repositories from 12-Factor Settings."""

    settings: Settings
    repo: SqlRepository
    registry: PluginRegistry
    cipher: SecretCipher
    http_client: SafeHttpClient
    secrets: SecretService
    plugins: PluginCatalogService
    audit: AuditService
    health: HealthService
    telemetry: TelemetryService
    auth: AuthService
    projects: ProjectService
    sources: SourceService
    uploads: UploadService
    conversations: ConversationService
    ingestion: IngestionService
    templates: TemplateService
    ontology: OntologyService
    evals: EvalService
    synthesis: SynthesisService


def build_container(
    settings: Optional[Settings] = None,
    registry: Optional[PluginRegistry] = None,
    http_client: Optional[SafeHttpClient] = None,
) -> AppContainer:
    """Construct and initialize the full modular ArchSynth service container."""
    cfg = settings or get_settings()
    configure_logging(cfg.log_level)

    repo = SqlRepository(cfg.database_url)
    repo.init_schema()

    plugin_registry = registry or build_default_registry(load_external_entry_points=True)
    cipher = SecretCipher(cfg.secret_encryption_key)
    client = http_client or SafeHttpClient(
        allow_private=cfg.allow_private_network_urls,
        allowed_private_hosts=cfg.allowed_private_hosts,
    )

    secret_svc = SecretService(cipher=cipher)
    plugin_svc = PluginCatalogService(registry=plugin_registry)
    audit_svc = AuditService()
    health_svc = HealthService(repo=repo, registry=plugin_registry)
    telemetry_svc = TelemetryService(repo=repo, registry=plugin_registry, settings=cfg)
    auth_svc = AuthService(repo=repo, settings=cfg, registry=plugin_registry)
    auth_svc.ensure_bootstrap_accounts()
    project_svc = ProjectService(
        repo=repo,
        plugins=plugin_svc,
        secrets=secret_svc,
        audit=audit_svc,
    )
    source_svc = SourceService(
        repo=repo,
        registry=plugin_registry,
        plugins=plugin_svc,
        projects=project_svc,
        secrets=secret_svc,
        audit=audit_svc,
        settings=cfg,
        http_client=client,
    )
    upload_svc = UploadService(projects=project_svc, sources=source_svc, settings=cfg)
    conversation_svc = ConversationService(
        repo=repo, registry=plugin_registry, projects=project_svc, telemetry=telemetry_svc
    )
    ingestion_svc = IngestionService(sources=source_svc, uploads=upload_svc, conversations=conversation_svc)
    template_svc = TemplateService(
        repo=repo,
        registry=plugin_registry,
        plugins=plugin_svc,
        projects=project_svc,
        sources=source_svc,
        secrets=secret_svc,
        audit=audit_svc,
    )
    ontology_svc = OntologyService(
        repo=repo,
        registry=plugin_registry,
        project_service=project_svc,
        ingestion_service=ingestion_svc,
        plugin_service=plugin_svc,
    )
    eval_svc = EvalService(
        repo=repo,
        registry=plugin_registry,
        project_service=project_svc,
        ingestion_service=ingestion_svc,
        ontology_service=ontology_svc,
        settings=cfg,
        telemetry_service=telemetry_svc,
    )
    synthesis_svc = SynthesisService(
        repo=repo,
        registry=plugin_registry,
        project_service=project_svc,
        ontology_service=ontology_svc,
        template_service=template_svc,
        telemetry_service=telemetry_svc,
        settings=cfg,
        http_client=client,
    )

    return AppContainer(
        settings=cfg,
        repo=repo,
        registry=plugin_registry,
        cipher=cipher,
        http_client=client,
        secrets=secret_svc,
        plugins=plugin_svc,
        audit=audit_svc,
        health=health_svc,
        telemetry=telemetry_svc,
        auth=auth_svc,
        projects=project_svc,
        sources=source_svc,
        uploads=upload_svc,
        conversations=conversation_svc,
        ingestion=ingestion_svc,
        templates=template_svc,
        ontology=ontology_svc,
        evals=eval_svc,
        synthesis=synthesis_svc,
    )
