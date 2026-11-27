"""Unit tests for modular backend services (Secret, PluginCatalog, Audit, Health, Ingestion facade)."""

from __future__ import annotations

import pytest

from archsynth.container import AppContainer
from archsynth.domain.errors import ValidationError
from archsynth.domain.models import DiagramStyleConfig, Role
from archsynth.domain.ontology import (
    ArchitectureOntology,
    OntologyEntity,
    OntologyEntityKind,
    OntologyRelation,
    RelationPredicate,
)
from archsynth.plugins.base import PluginCategory
from archsynth.services.audit_service import AuditService
from archsynth.utils.artifacts import build_architecture_artifacts, generate_mermaid_diagram

pytestmark = pytest.mark.unit


def test_secret_plugin_health_and_audit_services(container: AppContainer) -> None:
    # SecretService encrypt/decrypt/mask/merge
    enc = container.secrets.encrypt_config({"api_token": "tok-123", "nested": {"secret": "s1"}, "host": "h"})
    masked = container.secrets.decrypt_config(enc, mask=True)
    assert masked["api_token"] == "***REDACTED***"
    assert masked["nested"]["secret"] == "***REDACTED***"

    merged = container.secrets.merge_preserving_masked(
        {"api_token": "tok-123", "nested": {"secret": "s1"}, "host": "h"},
        {"api_token": "***REDACTED***", "nested": {"secret": "***REDACTED***"}, "host": "h2"},
    )
    assert merged["api_token"] == "tok-123"
    assert merged["nested"]["secret"] == "s1"
    assert merged["host"] == "h2"

    # PluginCatalogService descriptor & config validation
    desc = container.plugins.get_descriptor(PluginCategory.ONTOLOGY, "nvidia_auto_ontology")
    assert desc.name == "nvidia_auto_ontology"
    with pytest.raises(ValidationError, match="Invalid config"):
        container.plugins.validate_plugin_config(PluginCategory.SOURCES, "github", {})

    # HealthService
    assert container.health.liveness()["status"] == "alive"
    ready = container.health.readiness()
    assert ready["status"] == "ready"
    assert ready["plugins"]["sources"] == 7

    # AuditService ring buffer + secret redaction
    audit = AuditService(max_recent=2)
    audit.record("a1", "u1", "u@test.io", "project", "p1", {"api_key": "raw"})
    audit.record("a2", "u1", "u@test.io", "project", "p2")
    audit.record("a3", "u1", "u@test.io", "project", "p3")
    events = audit.recent_events(limit=5)
    assert len(events) == 2
    assert events[0].action == "a3"

    # IngestionService facade delegation coverage
    actor = container.auth.register("svc@test.io", "Svc", "Password123!", Role.ARCHITECT)
    proj = container.projects.create_project(actor, "Facade Proj")
    src = container.ingestion.attach_source(
        actor, proj.id, "document", "Doc", {"inline_content": "A calls B", "title": "Doc"}
    )
    assert len(container.ingestion.list_sources(actor, proj.id)) == 1
    up = container.ingestion.save_uploaded_file(actor, proj.id, "notes.md", b"# Hello", "cap")
    assert up.plugin_name == "document"
    msgs = container.ingestion.send_chat_message(actor, proj.id, "User calls API")
    assert len(msgs) == 2
    assert len(container.ingestion.list_chat_messages(actor, proj.id)) == 2

    # Adaptive synthesis based on how information was read (read_channels + auto_select_target)
    doc_run = container.synthesis.synthesize(
        actor,
        proj.id,
        read_channels=["document"],
        auto_select_target=True,
    )
    assert doc_run.output_target == "calm"
    assert doc_run.summary["auto_selected_target"] is True
    assert doc_run.summary["read_profile"]["dominant_channel"] == "document"
    assert "flowchart TD" in doc_run.summary["artifacts"]["mermaid_diagram"]
    assert "# Architecture Blueprint:" in doc_run.summary["artifacts"]["markdown_blueprint"]
    assert len(doc_run.summary["artifacts"]["graph_nodes"]) >= 1

    chat_run = container.synthesis.synthesize(
        actor,
        proj.id,
        read_channels=["conversation"],
        auto_select_target=True,
    )
    assert chat_run.output_target == "calm"
    assert chat_run.summary["read_profile"]["dominant_channel"] == "conversation"

    container.ingestion.delete_source(actor, proj.id, src.id)
    assert len(container.audit.recent_events(limit=10)) >= 3


def test_enterprise_and_fsi_diagram_frameworks() -> None:
    ont = ArchitectureOntology(
        project_id="p-fsi",
        project_name="Core Payments",
        entities=[
            OntologyEntity(id="act-c", name="Retail Customer", kind=OntologyEntityKind.ACTOR),
            OntologyEntity(
                id="if-api", name="Payments API", kind=OntologyEntityKind.INTERFACE, technology="REST"
            ),
            OntologyEntity(
                id="sys-pay", name="Payment Hub", kind=OntologyEntityKind.SYSTEM, technology="Java"
            ),
            OntologyEntity(
                id="data-led", name="Ledger DB", kind=OntologyEntityKind.DATA_ASSET, technology="Postgres"
            ),
            OntologyEntity(id="ctrl-pci", name="PCI-DSS", kind=OntologyEntityKind.CONTROL),
        ],
        relations=[
            OntologyRelation(
                id="r1",
                source_id="act-c",
                target_id="sys-pay",
                predicate=RelationPredicate.USES,
            )
        ],
    )
    for fw, expected_lane in [
        ("c4", "Software Systems"),
        ("togaf", "Business Architecture"),
        ("bian", "BIAN Service Domains & Execution"),
        ("finos_calm", "External Actors (DMZ)"),
        ("archimate", "Stakeholders & Motivation"),
        ("fsi_payments", "Middle Office (Order, Risk & Routing)"),
    ]:
        cfg = DiagramStyleConfig(framework=fw, layout_direction="LR")
        mermaid = generate_mermaid_diagram(ont, diagram_config=cfg)
        assert mermaid.startswith("flowchart LR")
        assert expected_lane in mermaid

    no_controls = DiagramStyleConfig(
        framework="bian",
        show_controls_overlay=False,
        show_edge_labels=False,
        show_trust_boundaries=False,
    )
    bundle = build_architecture_artifacts(ont, diagram_config=no_controls)
    assert "PCI-DSS" not in bundle["mermaid_diagram"]
    assert "subgraph" not in bundle["mermaid_diagram"]
    assert bundle["diagram_config"]["framework"] == "bian"
    app_sum = bundle["application_summary"]
    assert "Core Payments" in app_sum["executive_summary"]
    assert "Retail Customer" in app_sum["executive_summary"]
    assert "PCI-DSS" in app_sum["security_and_compliance"]
    assert len(app_sum["capabilities"]) >= 1
    assert len(app_sum["module_summaries"]) >= 1

    # Verify DiagramStyleConfig supports both Orbis and Mindwalk 3D visualizers
    assert DiagramStyleConfig().visualizer_3d == "orbis"
    mindwalk_cfg = DiagramStyleConfig(framework="c4", visualizer_3d="mindwalk")
    assert mindwalk_cfg.visualizer_3d == "mindwalk"

    # Verify all Architecture Lens personas tailor diagram config & blueprint insights
    from archsynth.utils.architecture_lenses import (
        ARCHITECTURE_LENSES,
        apply_lens_diagram_config,
        get_architecture_lens,
    )

    assert get_architecture_lens(None) is None
    assert apply_lens_diagram_config(mindwalk_cfg, None).framework == "c4"
    for lens_id in ARCHITECTURE_LENSES:
        profile = get_architecture_lens(lens_id)
        assert profile is not None
        adapted = apply_lens_diagram_config(mindwalk_cfg, lens_id)
        assert adapted.visualizer_3d == "mindwalk"
        assert adapted.framework == profile["diagram_framework"]
        lens_bundle = build_architecture_artifacts(ont, diagram_config=adapted, architecture_lens=profile)
        assert lens_bundle["architecture_lens"]["id"] == lens_id
        assert lens_bundle["application_summary"]["lens_title"] == profile["title"]
        assert len(lens_bundle["application_summary"]["lens_insights"]) >= 1
        assert f"{profile['title']} Lens" in lens_bundle["markdown_blueprint"]

    # Verify Mermaid diagram simplification on a large 18-entity ontology
    large_ont = ArchitectureOntology(
        project_id="p-large",
        project_name="Large Monorepo",
        entities=[
            OntologyEntity(id="sys-main", name="Main System", kind=OntologyEntityKind.SYSTEM),
            *[
                OntologyEntity(
                    id=f"comp-{i}",
                    name=f"Module {i}",
                    kind=OntologyEntityKind.COMPONENT,
                )
                for i in range(1, 18)
            ],
        ],
        relations=[
            OntologyRelation(
                id="r-use",
                source_id="comp-1",
                target_id="sys-main",
                predicate=RelationPredicate.USES,
            ),
            *[
                OntologyRelation(
                    id=f"r-part-{i}",
                    source_id=f"comp-{i}",
                    target_id="sys-main",
                    predicate=RelationPredicate.PART_OF,
                )
                for i in range(1, 18)
            ],
        ],
    )
    simple_mmd = generate_mermaid_diagram(large_ont, diagram_config=DiagramStyleConfig(detail_level="simple"))
    assert "Components" in simple_mmd
    assert "part of" not in simple_mmd
    detailed_mmd = generate_mermaid_diagram(
        large_ont, diagram_config=DiagramStyleConfig(detail_level="detailed")
    )
    assert "Module 17" in detailed_mmd
