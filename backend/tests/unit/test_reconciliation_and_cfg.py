"""Unit tests for Two-Track Doc Parser, Fact Manifest, CFG Builder, and Architecture Drift Reconciler."""

from __future__ import annotations

import pytest

from archsynth.domain.models import IngestedArtifact
from archsynth.domain.ontology import (
    ArchitectureOntology,
    DriftStatus,
    OntologyEntity,
    OntologyEntityKind,
)
from archsynth.plugins.analyzers.cfg_builder import (
    build_entity_cfg,
    build_polyglot_cfg,
    build_python_function_cfg,
)
from archsynth.plugins.analyzers.db_schema_parser import discover_database_schemas
from archsynth.plugins.analyzers.doc_contract_parser import (
    is_boilerplate_doc,
    parse_documentation_tracks,
)
from archsynth.plugins.analyzers.drift_reconciler import reconcile_architecture_drift
from archsynth.plugins.analyzers.fact_manifest import build_fact_manifest
from archsynth.plugins.analyzers.hierarchy_builder import build_recursive_code_hierarchy

pytestmark = pytest.mark.unit


def test_two_track_doc_parser_contracts_adrs_boilerplate_and_staleness() -> None:
    now_ts = 2_000_000_000.0
    old_ts = now_ts - (400 * 24 * 3600)
    artifacts = [
        IngestedArtifact(
            source_id="s1",
            plugin_name="local_folder",
            artifact_type="document",
            title="CHANGELOG.md",
            content="# Changelog\n- v1.0",
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="local_folder",
            artifact_type="code",
            title="openapi.yaml",
            content=(
                "openapi: 3.1.0\npaths:\n  /api/v1/orders:\n    post:\n      summary: Create an order\n"
            ),
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="local_folder",
            artifact_type="code",
            title="events/asyncapi.yaml",
            content="asyncapi: 2.6.0\nchannels:\n  orders.created:\n    description: Order created\n",
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="local_folder",
            artifact_type="code",
            title="proto/billing.proto",
            content="service Billing { rpc Charge (ChargeReq) returns (ChargeResp); }\n",
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="local_folder",
            artifact_type="code",
            title="schema/api.graphql",
            content="type Query { getOrder(id: ID!): Order }\n",
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="local_folder",
            artifact_type="document",
            title="docs/adr/004-payment-adapters.md",
            content=(
                "# ADR-004: Payment Adapters\n\n"
                "## Context\nMultiple PSPs.\n\n"
                "## Decision\nUse Adapter Pattern for Stripe and Redis caching.\n\n"
                "## Consequences\nCleaner isolation.\n"
            ),
            metadata={"mtime": old_ts},
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="local_folder",
            artifact_type="document",
            title="README.md",
            content=(
                "# Orders Platform\n\n"
                "## Architecture\n"
                "```mermaid\n"
                "flowchart TD\n"
                "  Gateway -->|routes| OrdersAPI\n"
                "```\n"
            ),
            metadata={"mtime": now_ts},
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="local_folder",
            artifact_type="code",
            title="backend/orders.py",
            content="def create_order():\n    return True\n",
            metadata={"mtime": now_ts},
        ),
    ]

    ont = ArchitectureOntology(project_id="p1", project_name="Orders")
    ctx = parse_documentation_tracks(artifacts, ont, "sys-orders")

    assert is_boilerplate_doc("CHANGELOG.md")
    assert "CHANGELOG.md" in ctx.boilerplate_skipped
    assert ctx.hard_contract_entities >= 4
    assert ctx.embedded_diagram_edges == 1
    assert len(ctx.adrs) == 1
    assert "Adapter Pattern" in ctx.adrs[0].decision
    assert "docs/adr/004-payment-adapters.md" in ctx.stale_docs
    assert "Architecture Decision Records" in ctx.prior_prompt_context


def test_fact_manifest_drift_reconciliation_stitching_and_guardrail() -> None:
    artifacts = [
        IngestedArtifact(
            source_id="s1",
            plugin_name="local_folder",
            artifact_type="code",
            title="backend/pyproject.toml",
            content='dependencies = ["stripe>=7.0", "twilio>=9.0"]\n',
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="local_folder",
            artifact_type="code",
            title="frontend/package.json",
            content='{"dependencies": {"axios": "^1.7.0"}}',
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="local_folder",
            artifact_type="code",
            title="docker-compose.yml",
            content="services:\n  db:\n    image: postgres:16\n",
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="local_folder",
            artifact_type="code",
            title="frontend/src/orders.ts",
            content='export function place() { return fetch("/api/v1/orders"); }\n',
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="local_folder",
            artifact_type="code",
            title="backend/api/orders.py",
            content=(
                "import stripe\n"
                "from fastapi import APIRouter\n"
                'router = APIRouter(prefix="/api/v1/orders")\n'
                '@router.post("")\n'
                "def create_order() -> dict:\n"
                "    return {'ok': True}\n"
            ),
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="local_folder",
            artifact_type="document",
            title="README.md",
            content="# Orders\nUses Stripe for billing and Redis for caching.\n",
        ),
    ]

    ont = ArchitectureOntology(project_id="p2", project_name="Orders")
    ont.upsert_entity(
        OntologyEntity(
            id="llm-hallucinated",
            name="Fake Service",
            kind=OntologyEntityKind.CONTAINER,
            code_evidence=["nonexistent/file.py:10"],
            attributes={"llm_inferred": True},
            confidence=0.9,
        )
    )
    doc_ctx = parse_documentation_tracks(artifacts, ont, "sys-orders")
    manifest = build_fact_manifest(artifacts, ont, "sys-orders")
    build_recursive_code_hierarchy(artifacts, ont, "sys-orders")
    report = reconcile_architecture_drift(ont, manifest, doc_ctx)

    by_name = {e.name: e for e in ont.entities}
    assert by_name["Stripe"].drift_status == DriftStatus.CONFIRMED
    assert by_name["Twilio"].drift_status == DriftStatus.UNDOCUMENTED_REALITY
    assert by_name["Redis"].drift_status == DriftStatus.DOCUMENTATION_DRIFT
    assert report.confirmed_count >= 1
    assert report.undocumented_reality_count >= 1
    assert report.documentation_drift_count >= 1
    assert ont.metadata["cross_layer_stitched_edges"] >= 1
    assert "unverified_llm_claim" in by_name["Fake Service"].tags
    assert by_name["Fake Service"].confidence <= 0.45


def test_python_and_polyglot_cfg_builder_with_io_in_loop_and_complexity() -> None:
    py_code = (
        "def process_orders(items, db):\n"
        "    if not items:\n"
        "        return []\n"
        "    results = []\n"
        "    for item in items:\n"
        "        try:\n"
        "            row = db.query(item)\n"
        "            results.append(row)\n"
        "        except RuntimeError:\n"
        "            raise ValueError('bad')\n"
        "        finally:\n"
        "            pass\n"
        "    return results\n"
    )
    cfg = build_python_function_cfg(
        py_code, "process_orders", entity_id="fn-1", source_path="backend/orders.py"
    )
    assert cfg.language == "python"
    assert cfg.branch_count == 1
    assert cfg.loop_count == 1
    assert cfg.exception_handlers == 1
    assert cfg.cyclomatic_complexity >= 4
    assert len(cfg.io_in_loop_warnings) == 1
    assert cfg.mermaid.startswith("flowchart TD")

    ts_code = (
        "export async function sync(items: string[]) {\n"
        "  if (!items.length) return;\n"
        "  for (const id of items) {\n"
        "    try { await fetch('/api/items/' + id); } catch (e) { throw e; }\n"
        "  }\n"
        "}\n"
    )
    ts_cfg = build_entity_cfg(
        entity_id="ts-1",
        entity_name="sync",
        source_path="frontend/sync.ts",
        source_content=ts_code,
    )
    assert ts_cfg.language == "typescript"
    assert ts_cfg.branch_count >= 1
    assert ts_cfg.loop_count >= 1
    assert ts_cfg.mermaid.startswith("flowchart TD")

    # Syntax-error Python falls back cleanly to polyglot walker
    fallback_cfg = build_polyglot_cfg("if (x) { return 1; }", entity_id="fb-1", source_path="a.js")
    assert fallback_cfg.language == "javascript"


def test_duplicate_interfaces_under_container_and_component_deduplicate_to_component() -> None:
    """APIs parsed under both a Container and a Component collapse to one canonical Component-owned API."""
    ont = ArchitectureOntology(project_id="p-dedup", project_name="Documind")
    ont.upsert_entity(OntologyEntity(id="cont-be", name="backend", kind=OntologyEntityKind.CONTAINER))
    ont.upsert_entity(
        OntologyEntity(
            id="comp-docs", name="documents.py", kind=OntologyEntityKind.COMPONENT, parent_id="cont-be"
        )
    )
    ont.upsert_entity(
        OntologyEntity(
            id="iface-cont",
            name="GET /api/v1/documents",
            kind=OntologyEntityKind.INTERFACE,
            parent_id="cont-be",
            code_evidence=["backend"],
        )
    )
    ont.upsert_entity(
        OntologyEntity(
            id="iface-comp",
            name="GET /api/v1/documents",
            kind=OntologyEntityKind.INTERFACE,
            parent_id="comp-docs",
            code_evidence=["backend/api/documents.py:12"],
            attributes={"openapi_operation": {"method": "GET", "path": "/api/v1/documents"}},
        )
    )
    ont.upsert_entity(
        OntologyEntity(
            id="iface-doc",
            name="GET /api/v1/documents",
            kind=OntologyEntityKind.INTERFACE,
            parent_id="cont-be",
            doc_evidence=["openapi.yaml#/paths//api/v1/documents"],
        )
    )

    manifest = build_fact_manifest([], ont, "sys-documind")
    doc_ctx = parse_documentation_tracks([], ont, "sys-documind")
    reconcile_architecture_drift(ont, manifest, doc_ctx)

    ifaces = [e for e in ont.entities if e.kind == OntologyEntityKind.INTERFACE]
    assert len(ifaces) == 1
    assert ifaces[0].id == "iface-comp"
    assert ifaces[0].parent_id == "comp-docs"
    assert ifaces[0].drift_status == DriftStatus.CONFIRMED


def test_database_schema_discovery_sql_sqlalchemy_prisma_drizzle_and_er_diagram() -> None:
    artifacts = [
        IngestedArtifact(
            source_id="s1",
            plugin_name="local_folder",
            artifact_type="code",
            title="db/migrations/001_init.sql",
            content=(
                "CREATE TABLE users (\n"
                "  id UUID PRIMARY KEY,\n"
                "  email VARCHAR(255) NOT NULL UNIQUE\n"
                ");\n"
                "CREATE TABLE documents (\n"
                "  id UUID PRIMARY KEY,\n"
                "  owner_id UUID NOT NULL REFERENCES users(id),\n"
                "  title TEXT NOT NULL\n"
                ");\n"
            ),
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="local_folder",
            artifact_type="code",
            title="backend/models.py",
            content=(
                "class AuditLog(Base):\n"
                '    __tablename__ = "audit_logs"\n'
                "    id: Mapped[int] = mapped_column(Integer, primary_key=True)\n"
                '    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id"), nullable=False)\n'
            ),
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="local_folder",
            artifact_type="code",
            title="prisma/schema.prisma",
            content=("model Workspace {\n  id String @id\n  slug String @unique\n  notes String?\n}\n"),
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="local_folder",
            artifact_type="code",
            title="web/schema.ts",
            content=(
                'export const sessions = pgTable("sessions", { id: text("id"), userId: text("user_id") });\n'
            ),
        ),
    ]

    ont = ArchitectureOntology(project_id="p-db", project_name="Documind")
    ont.upsert_entity(
        OntologyEntity(
            id="db-pg", name="PostgreSQL", kind=OntologyEntityKind.DATA_ASSET, technology="PostgreSQL"
        )
    )
    summary = discover_database_schemas(artifacts, ont, "sys-documind")

    assert summary["table_count"] == 5
    table_names = {t["table_name"] for t in summary["tables"]}
    assert table_names == {"users", "documents", "audit_logs", "Workspace", "sessions"}
    assert "erDiagram" in summary["er_mermaid"]
    assert "users ||--o{ documents" in summary["er_mermaid"]
    # Table entities are nested under PostgreSQL with db_schema metadata
    doc_tbl = next(e for e in ont.entities if e.name == "Table: documents")
    assert doc_tbl.parent_id == "db-pg"
    assert len(doc_tbl.attributes["db_schema"]["columns"]) == 3
    assert any(r.protocol == "FK" for r in ont.relations)


def test_classify_architecture_lenses_static_and_llm() -> None:
    from archsynth.utils.architecture_lenses import (
        ARCHITECTURE_LENSES,
        build_lens_insights,
        classify_architecture_lenses,
    )

    ont = ArchitectureOntology(project_id="p-lens", project_name="Documind")
    ont.upsert_entity(
        OntologyEntity(
            id="cont-fe", name="React frontend", kind=OntologyEntityKind.CONTAINER, technology="React"
        )
    )
    ont.upsert_entity(
        OntologyEntity(
            id="cont-be", name="FastAPI backend", kind=OntologyEntityKind.CONTAINER, technology="FastAPI"
        )
    )
    ont.upsert_entity(
        OntologyEntity(
            id="ev-kafka", name="Kafka Event Broker", kind=OntologyEntityKind.DATA_ASSET, technology="Kafka"
        )
    )
    ont.upsert_entity(
        OntologyEntity(
            id="ai-agent", name="LangGraph Agent", kind=OntologyEntityKind.COMPONENT, technology="OpenAI"
        )
    )
    ont.upsert_entity(OntologyEntity(id="db-1", name="PostgreSQL", kind=OntologyEntityKind.DATA_ASSET))
    ont.upsert_entity(OntologyEntity(id="ctrl-1", name="JWT Auth", kind=OntologyEntityKind.CONTROL))
    ont.metadata["database_schemas"] = {"table_count": 3}
    ont.metadata["fact_manifest"] = {
        "infra_services": ["postgres", "redis"],
        "commercial_sdks": ["stripe", "openai"],
    }

    static_report = classify_architecture_lenses(ont)
    assert static_report["category"] == "TOGAF BAITS"
    assert static_report["categories"] == [
        "Business",
        "Application",
        "Information",
        "Technology",
        "Security",
    ]
    assert static_report["classified_by"] == "static_heuristic"
    assert static_report["total_lenses"] == 14
    by_id = {item["lens_id"]: item for item in static_report["lenses"]}
    assert by_id["database_architect"]["applicable"] is True
    assert by_id["database_architect"]["priority"] == "primary"
    assert by_id["infrastructure_architect"]["applicable"] is True
    assert by_id["infrastructure_architect"]["priority"] == "primary"
    assert by_id["frontend_architect"]["applicable"] is True
    assert by_id["backend_architect"]["applicable"] is True
    assert by_id["event_driven_architect"]["applicable"] is True
    assert by_id["ai_ml_architect"]["applicable"] is True

    # Exercise build_lens_insights for all new lenses
    for lid in (
        "database_architect",
        "infrastructure_architect",
        "frontend_architect",
        "backend_architect",
        "event_driven_architect",
        "api_integration_architect",
        "ai_ml_architect",
        "devops_observability_architect",
    ):
        insights = build_lens_insights(ont, ARCHITECTURE_LENSES[lid])
        assert len(insights) >= 2

    # Exercise LLM refinement + entity semantic tier + domain/sub-domain estimation
    class FakeLLM:
        name = "openai"

        def complete(self, prompt: str, system_prompt: str = "", config: object = None) -> str:
            return (
                '```json\n{"lenses": [{"lens_id": "database_architect", "applicable": true, '
                '"priority": "primary", "rationale": "Relational PostgreSQL schema detected"}], '
                '"domain_estimates": [{"domain_name": "FastAPI backend", '
                '"sub_domains": ["Document Ingestion", "Auth"], '
                '"services": ["Document Service"], "microservices": ["doc-api"], '
                '"baits_domain": "Application", '
                '"architectural_style": "Hexagonal API Service", '
                '"rationale": "Owns REST routes and persistence"}], '
                '"entity_tiers": {"cont-fe": "Frontend UI", "cont-be": "Domain Service"}}\n```'
            )

    llm_report = classify_architecture_lenses(ont, llm_provider=FakeLLM())  # type: ignore[arg-type]
    assert llm_report["classified_by"] == "llm:openai"
    assert llm_report["entity_tiers"]["cont-fe"] == "Frontend UI"
    assert ont.entity_map()["cont-be"].attributes["semantic_tier"] == "Domain Service"
    assert llm_report["domain_estimates"][0]["sub_domains"] == ["Document Ingestion", "Auth"]
    assert llm_report["domain_estimates"][0]["services"] == ["Document Service"]
    assert llm_report["domain_estimates"][0]["microservices"] == ["doc-api"]
    assert ont.entity_map()["cont-be"].attributes["llm_domain_estimate"]["baits_domain"] == "Application"

    # Exercise resilient fallback when LLM returns malformed output
    class BrokenLLM:
        name = "openai"

        def complete(self, prompt: str, system_prompt: str = "", config: object = None) -> str:
            return "not-valid-json"

    fallback_report = classify_architecture_lenses(ont, llm_provider=BrokenLLM())  # type: ignore[arg-type]
    assert fallback_report["classified_by"] == "static_heuristic"


def test_super_admin_local_mode_enforcement_and_llm_connectivity() -> None:
    import pytest

    from archsynth.domain.errors import ValidationError
    from archsynth.domain.models import ProjectConfig, SystemRuntimeSettings
    from archsynth.plugins.registry import build_default_registry
    from archsynth.services.plugin_service import PluginCatalogService

    registry = build_default_registry(load_external_entry_points=False)
    svc = PluginCatalogService(registry=registry)

    # Local mode ON by default: mock LLM is allowed; default ontology engine is NVIDIA Auto-Ontology
    assert svc.get_system_settings().local_mode is True
    assert svc.get_system_settings().default_ontology_engine == "nvidia_auto_ontology"
    assert ProjectConfig().ontology_engine == "nvidia_auto_ontology"
    assert svc.test_llm_connection("mock", {})["ok"] is True

    # Super Admin can switch ontology engine to native_graph and tune ontology_rules
    updated_sys = svc.update_system_settings(
        SystemRuntimeSettings(local_mode=True, default_ontology_engine="native_graph")
    )
    assert updated_sys.default_ontology_engine == "native_graph"
    assert svc.ontology_override_active is True

    # Turn Local Mode OFF: mock LLM is blocked, missing API key is blocked
    svc.update_system_settings(SystemRuntimeSettings(local_mode=False))
    with pytest.raises(ValidationError, match="Local mode is disabled"):
        svc.validate_project_config(ProjectConfig(llm_provider="mock"))
    with pytest.raises(ValidationError, match="API key is required"):
        svc.validate_project_config(ProjectConfig(llm_provider="openai", llm_config={}))

    # Unreachable LLM blocks saving configuration with clear message
    class FailingLLM:
        name = "openai"

        def validate_config(self, cfg: dict[str, object]) -> object:
            return SystemRuntimeSettings()

        def complete(self, prompt: str, system_prompt: str = "", config: object = None) -> str:
            raise RuntimeError("Connection refused")

    orig_get_llm = registry.get_llm
    registry.get_llm = lambda _name: FailingLLM()  # type: ignore[method-assign,assignment,return-value]
    try:
        with pytest.raises(ValidationError, match="Unable to connect to LLM provider"):
            svc.validate_project_config(
                ProjectConfig(llm_provider="openai", llm_config={"api_key": "sk-test"})
            )
    finally:
        registry.get_llm = orig_get_llm  # type: ignore[method-assign]


def test_super_admin_user_profile_management_update_deactivate_password_and_delete(tmp_path: object) -> None:
    from pathlib import Path

    import pytest

    from archsynth.config import Settings
    from archsynth.container import build_container
    from archsynth.domain.errors import AuthenticationError, ValidationError
    from archsynth.domain.models import Role

    db_path = Path(str(tmp_path)) / "admin_users.db"
    container = build_container(Settings(database_url=f"sqlite:///{db_path}"))
    admin = container.auth.register(
        "super@test.io", "Super Admin", "SuperPass123!", Role.ADMIN, allow_admin_bootstrap=True
    )
    member = container.auth.register("dev@test.io", "Dev User", "InitialPass123!", Role.ARCHITECT)

    # Edit email and reset password, then verify login with new credentials
    updated = container.auth.admin_update_user(
        admin,
        member.id,
        email="dev.renamed@test.io",
        full_name="Dev Renamed",
        new_password="ResetPassword999!",
    )
    assert updated.email == "dev.renamed@test.io"
    assert updated.full_name == "Dev Renamed"
    authed_user, _ = container.auth.authenticate("dev.renamed@test.io", "ResetPassword999!")
    assert authed_user.id == member.id

    # Mark inactive -> login is rejected
    inactive = container.auth.admin_update_user(admin, member.id, is_active=False)
    assert inactive.is_active is False
    with pytest.raises(AuthenticationError):
        container.auth.authenticate("dev.renamed@test.io", "ResetPassword999!")

    # Admin cannot deactivate or delete own account
    with pytest.raises(ValidationError, match="cannot deactivate"):
        container.auth.admin_update_user(admin, admin.id, is_active=False)
    with pytest.raises(ValidationError, match="cannot delete"):
        container.auth.admin_delete_user(admin, admin.id)

    # Delete user profile
    container.auth.admin_delete_user(admin, member.id)
    assert all(u.id != member.id for u in container.auth.list_users(admin))
