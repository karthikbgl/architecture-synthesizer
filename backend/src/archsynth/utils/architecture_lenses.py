"""Role-based Architecture Lens profiles & hybrid static + LLM applicability classification."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from archsynth.domain.models import DiagramStyleConfig
from archsynth.domain.ontology import ArchitectureOntology, OntologyEntityKind
from archsynth.plugins.base import LLMProviderPlugin

BAITS_DOMAINS: List[str] = ["Business", "Application", "Information", "Technology", "Security"]

ARCHITECTURE_LENSES: Dict[str, Dict[str, Any]] = {
    "solution_architect": {
        "id": "solution_architect",
        "category": "Application",
        "title": "Solution Architecture",
        "tagline": "Containers, APIs, modules & end-to-end application workflows",
        "diagram_framework": "c4",
        "recommended_target": "structurizr",
        "recommended_format": "json",
        "show_trust_boundaries": True,
        "show_controls_overlay": True,
        "focus_kinds": [
            OntologyEntityKind.ACTOR.value,
            OntologyEntityKind.SYSTEM.value,
            OntologyEntityKind.CONTAINER.value,
            OntologyEntityKind.COMPONENT.value,
            OntologyEntityKind.INTERFACE.value,
            OntologyEntityKind.DATA_ASSET.value,
        ],
        "focus_areas": [
            "Container & microservice boundaries",
            "API contracts and integration protocols",
            "End-to-end runtime request workflows",
        ],
    },
    "enterprise_architect": {
        "id": "enterprise_architect",
        "category": "Business",
        "title": "Enterprise Architecture",
        "tagline": "Business capabilities, cross-system landscape & TOGAF/BIAN alignment",
        "diagram_framework": "togaf",
        "recommended_target": "calm",
        "recommended_format": "yaml",
        "show_trust_boundaries": True,
        "show_controls_overlay": True,
        "focus_kinds": [
            OntologyEntityKind.ACTOR.value,
            OntologyEntityKind.DOMAIN.value,
            OntologyEntityKind.SYSTEM.value,
            OntologyEntityKind.INTERFACE.value,
            OntologyEntityKind.CONTROL.value,
            OntologyEntityKind.METRIC.value,
        ],
        "focus_areas": [
            "Business-to-application capability alignment",
            "Enterprise domain boundaries & reuse",
            "Standards conformance and governance",
        ],
    },
    "security_architect": {
        "id": "security_architect",
        "category": "Security",
        "title": "Security Architecture",
        "tagline": "Trust boundaries, ingress perimeter, threat surface & compliance controls",
        "diagram_framework": "finos_calm",
        "recommended_target": "calm",
        "recommended_format": "json",
        "show_trust_boundaries": True,
        "show_controls_overlay": True,
        "focus_kinds": [
            OntologyEntityKind.ACTOR.value,
            OntologyEntityKind.INTERFACE.value,
            OntologyEntityKind.CONTROL.value,
            OntologyEntityKind.DATA_ASSET.value,
            OntologyEntityKind.SYSTEM.value,
        ],
        "focus_areas": [
            "DMZ, perimeter ingress & zero-trust zones",
            "Security, encryption & regulatory controls",
            "Regulated data vault protection",
        ],
    },
    "data_architect": {
        "id": "data_architect",
        "category": "Information",
        "title": "Data Architecture",
        "tagline": "Data stores, ledgers, persistence lineage & analytical flows",
        "diagram_framework": "fsi_payments",
        "recommended_target": "calm",
        "recommended_format": "json",
        "show_trust_boundaries": True,
        "show_controls_overlay": True,
        "focus_kinds": [
            OntologyEntityKind.DATA_ASSET.value,
            OntologyEntityKind.CONTAINER.value,
            OntologyEntityKind.COMPONENT.value,
            OntologyEntityKind.INTERFACE.value,
            OntologyEntityKind.CONTROL.value,
        ],
        "focus_areas": [
            "Databases, ledgers & event streams",
            "Read/write persistence & data lineage",
            "Data governance and retention controls",
        ],
    },
    "information_architect": {
        "id": "information_architect",
        "category": "Information",
        "title": "Information Architecture",
        "tagline": "Domain taxonomy, certified business glossary & semantic clarity",
        "diagram_framework": "archimate",
        "recommended_target": "calm",
        "recommended_format": "yaml",
        "show_trust_boundaries": True,
        "show_controls_overlay": False,
        "focus_kinds": [
            OntologyEntityKind.DOMAIN.value,
            OntologyEntityKind.ACTOR.value,
            OntologyEntityKind.DATA_ASSET.value,
            OntologyEntityKind.SYSTEM.value,
            OntologyEntityKind.INTERFACE.value,
        ],
        "focus_areas": [
            "Canonical business glossary & definitions",
            "Domain taxonomy and stakeholder semantics",
            "Conceptual information flows",
        ],
    },
    "cloud_platform_architect": {
        "id": "cloud_platform_architect",
        "category": "Technology",
        "title": "Cloud Architecture",
        "tagline": "Runtime topology, managed cloud services, resilience & observability",
        "diagram_framework": "c4",
        "recommended_target": "c4",
        "recommended_format": "json",
        "show_trust_boundaries": True,
        "show_controls_overlay": True,
        "focus_kinds": [
            OntologyEntityKind.CONTAINER.value,
            OntologyEntityKind.SYSTEM.value,
            OntologyEntityKind.INTERFACE.value,
            OntologyEntityKind.DATA_ASSET.value,
            OntologyEntityKind.METRIC.value,
            OntologyEntityKind.CONTROL.value,
        ],
        "focus_areas": [
            "Deployable workloads & cloud topology",
            "Network protocols and service interfaces",
            "Observability, SLIs & resilience controls",
        ],
    },
    "database_architect": {
        "id": "database_architect",
        "category": "Information",
        "title": "Database Architecture",
        "tagline": "Relational & document schemas, tables, PK/FK keys, migrations & ER diagrams",
        "diagram_framework": "fsi_payments",
        "recommended_target": "calm",
        "recommended_format": "json",
        "show_trust_boundaries": False,
        "show_controls_overlay": True,
        "focus_kinds": [
            OntologyEntityKind.DATA_ASSET.value,
            OntologyEntityKind.COMPONENT.value,
            OntologyEntityKind.CONTAINER.value,
        ],
        "focus_areas": [
            "Discovered tables, columns, PK/FK constraints & ER diagrams",
            "ORM models, SQL migrations & indexing strategy",
            "Persistence boundaries and referential integrity",
        ],
    },
    "infrastructure_architect": {
        "id": "infrastructure_architect",
        "category": "Technology",
        "title": "Infrastructure Architecture",
        "tagline": "Docker/Kubernetes, Terraform IaC, networking, compute & deployment pipelines",
        "diagram_framework": "c4",
        "recommended_target": "c4",
        "recommended_format": "yaml",
        "show_trust_boundaries": True,
        "show_controls_overlay": True,
        "focus_kinds": [
            OntologyEntityKind.CONTAINER.value,
            OntologyEntityKind.DATA_ASSET.value,
            OntologyEntityKind.CONTROL.value,
            OntologyEntityKind.METRIC.value,
        ],
        "focus_areas": [
            "Container orchestration, Docker Compose & Kubernetes manifests",
            "Infrastructure-as-Code (Terraform/Helm) & environment topology",
            "Networking, ingress, and runtime isolation",
        ],
    },
    "frontend_architect": {
        "id": "frontend_architect",
        "category": "Application",
        "title": "Front End",
        "tagline": "UI apps, React/Vue/Next.js components, routing, state & client-to-API flows",
        "diagram_framework": "c4",
        "recommended_target": "c4",
        "recommended_format": "json",
        "show_trust_boundaries": False,
        "show_controls_overlay": False,
        "focus_kinds": [
            OntologyEntityKind.ACTOR.value,
            OntologyEntityKind.CONTAINER.value,
            OntologyEntityKind.COMPONENT.value,
            OntologyEntityKind.INTERFACE.value,
        ],
        "focus_areas": [
            "SPA/SSR pages, component hierarchy & client state",
            "User journeys & frontend-to-API integration",
            "Build tooling, bundles & client performance",
        ],
    },
    "backend_architect": {
        "id": "backend_architect",
        "category": "Application",
        "title": "Back End",
        "tagline": "API servers, controllers, domain services, repositories & business logic",
        "diagram_framework": "c4",
        "recommended_target": "structurizr",
        "recommended_format": "json",
        "show_trust_boundaries": True,
        "show_controls_overlay": False,
        "focus_kinds": [
            OntologyEntityKind.CONTAINER.value,
            OntologyEntityKind.COMPONENT.value,
            OntologyEntityKind.INTERFACE.value,
            OntologyEntityKind.DATA_ASSET.value,
        ],
        "focus_areas": [
            "Transport handlers, controllers & middleware",
            "Domain services, repositories & transaction boundaries",
            "Server-side control flow & error handling",
        ],
    },
    "event_driven_architect": {
        "id": "event_driven_architect",
        "category": "Application",
        "title": "Event-Driven & Messaging",
        "tagline": "Kafka/RabbitMQ/SQS topics, queues, async producers/consumers & webhooks",
        "diagram_framework": "fsi_payments",
        "recommended_target": "calm",
        "recommended_format": "yaml",
        "show_trust_boundaries": True,
        "show_controls_overlay": True,
        "focus_kinds": [
            OntologyEntityKind.CONTAINER.value,
            OntologyEntityKind.DATA_ASSET.value,
            OntologyEntityKind.INTERFACE.value,
        ],
        "focus_areas": [
            "Event brokers, topics, queues & AsyncAPI contracts",
            "Producer/consumer decoupling & dead-letter handling",
            "Outbox patterns, idempotency & saga workflows",
        ],
    },
    "api_integration_architect": {
        "id": "api_integration_architect",
        "category": "Application",
        "title": "API & Integration",
        "tagline": "REST/GraphQL/gRPC contracts, OpenAPI specs, external SDKs & partner webhooks",
        "diagram_framework": "c4",
        "recommended_target": "structurizr",
        "recommended_format": "json",
        "show_trust_boundaries": True,
        "show_controls_overlay": True,
        "focus_kinds": [
            OntologyEntityKind.INTERFACE.value,
            OntologyEntityKind.CONTAINER.value,
            OntologyEntityKind.SYSTEM.value,
        ],
        "focus_areas": [
            "OpenAPI, GraphQL & gRPC interface contracts",
            "Third-party commercial SDK & SaaS integrations",
            "Versioning, rate limiting & contract drift",
        ],
    },
    "ai_ml_architect": {
        "id": "ai_ml_architect",
        "category": "Application",
        "title": "AI & ML / Agents",
        "tagline": "LLM providers, agent workflows, vector stores, embeddings & safety guardrails",
        "diagram_framework": "c4",
        "recommended_target": "calm",
        "recommended_format": "json",
        "show_trust_boundaries": True,
        "show_controls_overlay": True,
        "focus_kinds": [
            OntologyEntityKind.CONTAINER.value,
            OntologyEntityKind.COMPONENT.value,
            OntologyEntityKind.DATA_ASSET.value,
            OntologyEntityKind.CONTROL.value,
        ],
        "focus_areas": [
            "LLM model providers, prompt pipelines & agent graphs",
            "RAG retrieval, embeddings & vector databases",
            "Guardrails, evaluations & hallucination controls",
        ],
    },
    "devops_observability_architect": {
        "id": "devops_observability_architect",
        "category": "Technology",
        "title": "DevOps & Observability",
        "tagline": "CI/CD pipelines, containers, tracing, metrics, logging & SRE readiness",
        "diagram_framework": "c4",
        "recommended_target": "c4",
        "recommended_format": "yaml",
        "show_trust_boundaries": False,
        "show_controls_overlay": True,
        "focus_kinds": [
            OntologyEntityKind.CONTAINER.value,
            OntologyEntityKind.METRIC.value,
            OntologyEntityKind.CONTROL.value,
        ],
        "focus_areas": [
            "CI/CD build, test & release automation",
            "Distributed tracing, metrics & structured logging",
            "Health checks, SLOs & deployment resilience",
        ],
    },
}


def get_architecture_lens(lens_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """Return a copy of the requested Architecture Lens profile, or None if unset/unknown."""
    if not lens_id:
        return None
    profile = ARCHITECTURE_LENSES.get(lens_id)
    return dict(profile) if profile else None


def apply_lens_diagram_config(
    base_config: DiagramStyleConfig,
    lens_id: Optional[str],
) -> DiagramStyleConfig:
    """Adapt diagram notation & overlay defaults for the chosen persona while keeping 3D preferences."""
    profile = get_architecture_lens(lens_id)
    if not profile:
        return base_config
    return base_config.model_copy(
        update={
            "framework": str(profile["diagram_framework"]),
            "show_trust_boundaries": bool(profile["show_trust_boundaries"]),
            "show_controls_overlay": bool(profile["show_controls_overlay"]),
        }
    )


def build_lens_insights(
    ontology: ArchitectureOntology,
    lens_profile: Dict[str, Any],
) -> List[str]:
    """Derive persona-specific architectural highlights grounded in the project's ontology."""
    lens_id = str(lens_profile["id"])
    by_kind: Dict[OntologyEntityKind, List[str]] = {k: [] for k in OntologyEntityKind}
    for ent in ontology.entities:
        by_kind[ent.kind].append(ent.name)

    insights: List[str] = []
    if lens_id == "security_architect":
        controls = by_kind[OntologyEntityKind.CONTROL]
        interfaces = by_kind[OntologyEntityKind.INTERFACE]
        stores = by_kind[OntologyEntityKind.DATA_ASSET]
        insights.append(
            f"Security controls mapped ({len(controls)}): {', '.join(controls[:6]) or 'None detected yet'}."
        )
        insights.append(
            f"External/perimeter ingress points ({len(interfaces)}): "
            f"{', '.join(interfaces[:6]) or 'No public interfaces detected'}."
        )
        insights.append(
            f"Protected data stores in vault zone ({len(stores)}): {', '.join(stores[:6]) or 'None'}."
        )
    elif lens_id == "data_architect":
        stores = by_kind[OntologyEntityKind.DATA_ASSET]
        data_rels = [
            r
            for r in ontology.relations
            if r.predicate.value in {"persists_in", "reads_from", "publishes_to"}
        ]
        store_list = ", ".join(stores[:6]) or "None detected yet"
        insights.append(f"Data assets & persistence stores ({len(stores)}): {store_list}.")
        insights.append(f"Tracked read/write/stream lineage links: {len(data_rels)} relationship(s).")
    elif lens_id == "information_architect":
        terms = [t.term for t in ontology.business_terms]
        domains = by_kind[OntologyEntityKind.DOMAIN]
        term_list = ", ".join(terms[:6]) or "None added yet"
        domain_list = ", ".join(domains[:6]) or "Core system"
        insights.append(f"Certified business glossary terms ({len(terms)}): {term_list}.")
        insights.append(f"Business domains & semantic groupings ({len(domains)}): {domain_list}.")
    elif lens_id == "enterprise_architect":
        systems = by_kind[OntologyEntityKind.SYSTEM]
        domains = by_kind[OntologyEntityKind.DOMAIN]
        controls = by_kind[OntologyEntityKind.CONTROL]
        insights.append(
            f"Enterprise systems ({len(systems)}) across {len(domains)} domain(s): "
            f"{', '.join(systems[:6]) or ontology.project_name}."
        )
        insights.append(
            f"Governance & compliance overlays: {len(controls)} control(s), "
            f"{len(ontology.business_terms)} business term(s)."
        )
    elif lens_id == "database_architect":
        db_meta = ontology.metadata.get("database_schemas") or {}
        table_count = int(db_meta.get("table_count", 0)) if isinstance(db_meta, dict) else 0
        stores = by_kind[OntologyEntityKind.DATA_ASSET]
        insights.append(
            f"Discovered {table_count} database table schema(s) across {len(stores)} data asset(s)."
        )
        fk_edges = sum(1 for r in ontology.relations if r.protocol == "FK")
        insights.append(f"Mapped {fk_edges} foreign-key relationship(s) for ER schema analysis.")
    elif lens_id == "infrastructure_architect":
        manifest = ontology.metadata.get("fact_manifest") or {}
        infra_list = manifest.get("infra_services", []) if isinstance(manifest, dict) else []
        containers = by_kind[OntologyEntityKind.CONTAINER]
        infra_names = ", ".join(infra_list[:6]) or "Standard container runtime"
        cont_names = ", ".join(containers[:6]) or "Single unit"
        insights.append(f"Infrastructure services ({len(infra_list)}): {infra_names}.")
        insights.append(f"Deployable containers/packages ({len(containers)}): {cont_names}.")
    elif lens_id == "cloud_platform_architect":
        containers = by_kind[OntologyEntityKind.CONTAINER]
        protocols = sorted({r.protocol for r in ontology.relations if r.protocol})
        insights.append(
            f"Runtime containers & deployable workloads ({len(containers)}): "
            f"{', '.join(containers[:6]) or 'Single runtime'}."
        )
        insights.append(
            f"Observed transport protocols: {', '.join(protocols[:6]) or 'Standard HTTPS/Internal'}."
        )
    elif lens_id in _LAYER_LENS_IDS:
        insights.extend(_build_layer_lens_insights(ontology, lens_id, by_kind))
    else:
        # Solution Architect default
        containers = by_kind[OntologyEntityKind.CONTAINER] + by_kind[OntologyEntityKind.COMPONENT]
        interfaces = by_kind[OntologyEntityKind.INTERFACE]
        insights.append(
            f"Solution building blocks ({len(containers)} services/modules) exposing "
            f"{len(interfaces)} interface(s)."
        )
        insights.append(
            f"Mapped {len(ontology.relations)} component interaction(s) across "
            f"{len(ontology.entities)} ontology entities."
        )

    return insights


_LAYER_LENS_IDS = {
    "frontend_architect",
    "backend_architect",
    "event_driven_architect",
    "api_integration_architect",
    "ai_ml_architect",
    "devops_observability_architect",
}

_FRONTEND_KW = ("react", "vue", "next", "angular", "svelte", "vite", "frontend", "web", "tsx", "jsx", "ui")
_BACKEND_KW = (
    "fastapi",
    "flask",
    "django",
    "express",
    "nest",
    "spring",
    "backend",
    "server",
    "api",
    "service",
)
_EVENT_KW = (
    "kafka",
    "rabbitmq",
    "sqs",
    "sns",
    "pubsub",
    "nats",
    "celery",
    "bull",
    "event",
    "queue",
    "broker",
    "webhook",
    "asyncapi",
)
_AI_KW = (
    "openai",
    "anthropic",
    "gemini",
    "langchain",
    "langgraph",
    "llm",
    "agent",
    "vector",
    "embedding",
    "rag",
    "pinecone",
    "pgvector",
    "qdrant",
    "chroma",
    "guardrail",
)
_DEVOPS_KW = (
    "docker",
    "kubernetes",
    "k8s",
    "terraform",
    "helm",
    "ci",
    "github",
    "prometheus",
    "grafana",
    "opentelemetry",
    "datadog",
    "sentry",
    "telemetry",
    "trace",
)


def _entity_text(ent: Any) -> str:
    return " ".join(
        [
            str(ent.name or ""),
            str(ent.technology or ""),
            str(ent.description or ""),
            " ".join(ent.provenance[:4]),
        ]
    ).lower()


def _matching_entity_names(ontology: ArchitectureOntology, keywords: tuple[str, ...]) -> List[str]:
    return [ent.name for ent in ontology.entities if any(k in _entity_text(ent) for k in keywords)]


def _build_layer_lens_insights(
    ontology: ArchitectureOntology,
    lens_id: str,
    by_kind: Dict[OntologyEntityKind, List[str]],
) -> List[str]:
    manifest = ontology.metadata.get("fact_manifest") or {}
    sdks = manifest.get("commercial_sdks", []) if isinstance(manifest, dict) else []
    infra = manifest.get("infra_services", []) if isinstance(manifest, dict) else []

    if lens_id == "frontend_architect":
        fe_nodes = _matching_entity_names(ontology, _FRONTEND_KW)
        return [
            f"Front-end modules/apps ({len(fe_nodes)}): {', '.join(fe_nodes[:6]) or 'None detected yet'}.",
            f"User-facing actors ({len(by_kind[OntologyEntityKind.ACTOR])}) & API endpoints "
            f"({len(by_kind[OntologyEntityKind.INTERFACE])}).",
        ]
    if lens_id == "backend_architect":
        be_nodes = _matching_entity_names(ontology, _BACKEND_KW)
        return [
            f"Back-end services/modules ({len(be_nodes)}): {', '.join(be_nodes[:6]) or 'None detected yet'}.",
            f"Server APIs ({len(by_kind[OntologyEntityKind.INTERFACE])}) & persistence stores "
            f"({len(by_kind[OntologyEntityKind.DATA_ASSET])}).",
        ]
    if lens_id == "event_driven_architect":
        ev_nodes = _matching_entity_names(ontology, _EVENT_KW)
        pub_rels = [r for r in ontology.relations if r.predicate.value == "publishes_to"]
        ev_list = ", ".join(ev_nodes[:6]) or "None detected yet"
        return [
            f"Event/messaging components ({len(ev_nodes)}): {ev_list}.",
            f"Asynchronous publish/subscribe links mapped: {len(pub_rels)}.",
        ]
    if lens_id == "api_integration_architect":
        ifaces = by_kind[OntologyEntityKind.INTERFACE]
        iface_list = ", ".join(ifaces[:6]) or "None detected yet"
        return [
            f"Exposed/consumed API contracts ({len(ifaces)}): {iface_list}.",
            f"External SDKs & integrations ({len(sdks)}): {', '.join(sdks[:6]) or 'None detected'}.",
        ]
    if lens_id == "ai_ml_architect":
        ai_nodes = _matching_entity_names(ontology, _AI_KW)
        return [
            f"AI/LLM & agent components ({len(ai_nodes)}): {', '.join(ai_nodes[:6]) or 'None detected yet'}.",
            f"Safety/governance controls mapped: {len(by_kind[OntologyEntityKind.CONTROL])}.",
        ]
    # devops_observability_architect
    dev_nodes = _matching_entity_names(ontology, _DEVOPS_KW)
    return [
        f"DevOps/telemetry nodes ({len(dev_nodes)}): {', '.join(dev_nodes[:6]) or 'Standard runtime'}.",
        f"Infrastructure services ({len(infra)}) & metrics ({len(by_kind[OntologyEntityKind.METRIC])}).",
    ]


def _deterministic_lens_scores(ontology: ArchitectureOntology) -> List[Dict[str, Any]]:
    by_kind: Dict[OntologyEntityKind, int] = dict.fromkeys(OntologyEntityKind, 0)
    for ent in ontology.entities:
        by_kind[ent.kind] = by_kind.get(ent.kind, 0) + 1
    db_meta = ontology.metadata.get("database_schemas") or {}
    table_count = int(db_meta.get("table_count", 0)) if isinstance(db_meta, dict) else 0
    manifest = ontology.metadata.get("fact_manifest") or {}
    infra_count = len(manifest.get("infra_services", [])) if isinstance(manifest, dict) else 0
    sdk_list = manifest.get("commercial_sdks", []) if isinstance(manifest, dict) else []
    sdk_count = len(sdk_list)

    n_sys = by_kind[OntologyEntityKind.SYSTEM]
    n_cont = by_kind[OntologyEntityKind.CONTAINER]
    n_iface = by_kind[OntologyEntityKind.INTERFACE]
    n_data = by_kind[OntologyEntityKind.DATA_ASSET]
    n_ctrl = by_kind[OntologyEntityKind.CONTROL]
    n_dom = by_kind[OntologyEntityKind.DOMAIN]
    n_met = by_kind[OntologyEntityKind.METRIC]
    n_terms = len(ontology.business_terms)

    n_fe = len(_matching_entity_names(ontology, _FRONTEND_KW))
    n_be = len(_matching_entity_names(ontology, _BACKEND_KW))
    n_ev = len(_matching_entity_names(ontology, _EVENT_KW)) + sum(
        1 for r in ontology.relations if r.predicate.value == "publishes_to"
    )
    n_ai = len(_matching_entity_names(ontology, _AI_KW)) + sum(
        1 for s in sdk_list if any(k in str(s).lower() for k in _AI_KW)
    )
    n_dev = len(_matching_entity_names(ontology, _DEVOPS_KW))

    rules: List[tuple[str, bool, str, str]] = [
        (
            "enterprise_architect",
            n_sys + n_cont >= 2 or sdk_count > 0,
            "primary" if n_cont >= 2 else "secondary",
            f"Multi-service / partner landscape ({n_cont} services, {sdk_count} external SDKs).",
        ),
        (
            "solution_architect",
            True,
            "primary",
            f"Core application architecture ({n_cont} containers, {n_iface} APIs).",
        ),
        (
            "database_architect",
            table_count > 0 or n_data > 0,
            "primary" if table_count > 0 else "secondary",
            f"{table_count} table schema(s) and {n_data} data asset(s) detected.",
        ),
        (
            "security_architect",
            n_ctrl > 0 or n_iface > 0,
            "primary" if n_ctrl > 0 else "secondary",
            f"{n_ctrl} security control(s) and {n_iface} exposed interface(s).",
        ),
        (
            "data_architect",
            n_data > 0,
            "primary" if n_data >= 2 else "secondary",
            f"{n_data} persistent data store(s) / lineage entities.",
        ),
        (
            "information_architect",
            n_terms > 0 or n_dom > 0,
            "secondary",
            f"{n_terms} business term(s) and {n_dom} domain group(s).",
        ),
        (
            "infrastructure_architect",
            infra_count > 0 or n_cont >= 2,
            "primary" if infra_count > 0 else "secondary",
            f"{infra_count} IaC/Compose service(s) and {n_cont} deployable unit(s).",
        ),
        (
            "cloud_platform_architect",
            infra_count > 0 or n_met > 0 or sdk_count > 0,
            "secondary",
            f"Cloud/runtime signals: {infra_count} infra service(s), {n_met} telemetry node(s).",
        ),
        (
            "frontend_architect",
            n_fe > 0,
            "primary" if n_fe >= 2 else "secondary",
            f"{n_fe} front-end/UI module(s) detected.",
        ),
        (
            "backend_architect",
            n_be > 0 or n_iface > 0,
            "primary" if n_be >= 2 or n_iface > 0 else "secondary",
            f"{n_be} back-end module(s) and {n_iface} API endpoint(s) detected.",
        ),
        (
            "event_driven_architect",
            n_ev > 0,
            "primary" if n_ev >= 2 else "secondary",
            f"{n_ev} event/queue/async messaging signal(s) detected.",
        ),
        (
            "api_integration_architect",
            n_iface > 0 or sdk_count > 0,
            "primary" if n_iface > 0 else "secondary",
            f"{n_iface} API contract(s) and {sdk_count} external SDK integration(s).",
        ),
        (
            "ai_ml_architect",
            n_ai > 0,
            "primary" if n_ai >= 2 else "secondary",
            f"{n_ai} AI/LLM, vector store, or agent pipeline signal(s) detected.",
        ),
        (
            "devops_observability_architect",
            n_dev > 0 or infra_count > 0 or n_met > 0,
            "secondary",
            f"{n_dev} DevOps/CI signal(s), {infra_count} infra service(s), {n_met} metric(s).",
        ),
    ]
    return [
        {
            "lens_id": lid,
            "category": ARCHITECTURE_LENSES[lid]["category"],
            "title": ARCHITECTURE_LENSES[lid]["title"],
            "applicable": applicable,
            "priority": priority if applicable else "not_applicable",
            "rationale": rationale,
            "source": "static",
        }
        for lid, applicable, priority, rationale in rules
    ]


def _extract_parsed_domains(ontology: ArchitectureOntology) -> List[Dict[str, Any]]:
    """Collect discovered domains, sub-domains, services & microservices for static + LLM estimation."""
    domains: List[Dict[str, Any]] = []
    seen: set[str] = set()
    domain_map = ontology.metadata.get("domain_map") or {}
    if isinstance(domain_map, dict):
        for svc in domain_map.get("services", []) or []:
            if not isinstance(svc, dict):
                continue
            name = str(svc.get("service_name") or svc.get("boundary_path") or "").strip()
            if not name or name.lower() in seen:
                continue
            seen.add(name.lower())
            role = str(svc.get("architectural_role") or "Service")
            is_micro = any(k in role.lower() for k in ("micro", "worker", "api", "service", "frontend"))
            domains.append(
                {
                    "domain_name": name,
                    "sub_domains": [str(c) for c in (svc.get("capabilities") or [])[:6]],
                    "services": [name],
                    "microservices": [name] if is_micro else [],
                    "baits_domain": "Application",
                    "architectural_style": role,
                    "source": "static",
                }
            )
    for ent in ontology.entities:
        if ent.kind not in {OntologyEntityKind.DOMAIN, OntologyEntityKind.CONTAINER}:
            continue
        if ent.name.lower() in seen:
            continue
        seen.add(ent.name.lower())
        children = [c for c in ontology.entities if c.parent_id == ent.id]
        sub_domains = [c.name for c in children if c.kind == OntologyEntityKind.COMPONENT][:8]
        svc_children = [c.name for c in children if c.kind == OntologyEntityKind.CONTAINER][:8]
        is_container = ent.kind == OntologyEntityKind.CONTAINER
        domains.append(
            {
                "domain_name": ent.name,
                "sub_domains": sub_domains,
                "services": svc_children or ([ent.name] if is_container else []),
                "microservices": [ent.name] if is_container else svc_children,
                "baits_domain": "Business" if ent.kind == OntologyEntityKind.DOMAIN else "Application",
                "architectural_style": ent.technology or ent.kind.value,
                "source": "static",
            }
        )
    return domains[:20]


def _apply_llm_domain_estimates(
    parsed: Dict[str, Any],
    fallback_domains: List[Dict[str, Any]],
    ontology: ArchitectureOntology,
    provider_name: str,
) -> List[Dict[str, Any]]:
    raw_estimates = parsed.get("domain_estimates")
    if not isinstance(raw_estimates, list) or not raw_estimates:
        return fallback_domains
    refined: List[Dict[str, Any]] = []
    by_name = {e.name.lower(): e for e in ontology.entities}
    for item in raw_estimates[:20]:
        if not isinstance(item, dict) or not item.get("domain_name"):
            continue
        dname = str(item["domain_name"]).strip()
        baits = str(item.get("baits_domain") or "Application")
        if baits not in BAITS_DOMAINS:
            baits = "Application"
        entry: Dict[str, Any] = {
            "domain_name": dname,
            "sub_domains": [str(s) for s in (item.get("sub_domains") or [])[:10]],
            "services": [str(s) for s in (item.get("services") or [])[:10]],
            "microservices": [str(s) for s in (item.get("microservices") or [])[:10]],
            "baits_domain": baits,
            "architectural_style": str(item.get("architectural_style") or "Modular Service")[:80],
            "rationale": str(item.get("rationale") or "")[:180],
            "source": f"llm:{provider_name}",
        }
        refined.append(entry)
        if dname.lower() in by_name:
            by_name[dname.lower()].attributes["llm_domain_estimate"] = entry
    return refined or fallback_domains


def _apply_llm_lens_classification(
    parsed: Dict[str, Any],
    lenses: List[Dict[str, Any]],
    ontology: ArchitectureOntology,
    provider_name: str,
) -> Dict[str, str]:
    by_id = {item["lens_id"]: item for item in lenses}
    for item in parsed.get("lenses", []) or []:
        if not isinstance(item, dict) or item.get("lens_id") not in by_id:
            continue
        target = by_id[item["lens_id"]]
        target["applicable"] = bool(item.get("applicable", target["applicable"]))
        prio = str(item.get("priority") or target["priority"])
        if prio in {"primary", "secondary", "not_applicable"}:
            target["priority"] = prio
        if item.get("rationale"):
            target["rationale"] = str(item["rationale"])[:180]
        target["source"] = f"llm:{provider_name}"

    entity_tiers: Dict[str, str] = {}
    raw_tiers = parsed.get("entity_tiers") or {}
    if isinstance(raw_tiers, dict):
        ent_map = ontology.entity_map()
        for eid, tier in raw_tiers.items():
            if eid in ent_map and isinstance(tier, str) and tier.strip():
                entity_tiers[eid] = tier.strip()
                ent_map[eid].attributes["semantic_tier"] = tier.strip()
    return entity_tiers


def classify_architecture_lenses(
    ontology: ArchitectureOntology,
    llm_provider: Optional[LLMProviderPlugin] = None,
    llm_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Classify TOGAF BAITS lenses, entity tiers & domain/sub-domain estimates via static + LLM."""
    lenses = _deterministic_lens_scores(ontology)
    domain_estimates = _extract_parsed_domains(ontology)
    entity_tiers: Dict[str, str] = {}
    used_llm = False

    if llm_provider is not None and llm_provider.name != "mock":
        db_meta = ontology.metadata.get("database_schemas") or {}
        db_tables = [
            str(t.get("table_name"))
            for t in (db_meta.get("tables") or [])[:25]
            if isinstance(t, dict) and t.get("table_name")
        ]
        summary_payload = {
            "project": ontology.project_name,
            "parsed_domains": domain_estimates,
            "entities": [
                {"id": e.id, "name": e.name, "kind": e.kind.value, "tech": e.technology}
                for e in ontology.entities[:40]
            ],
            "fact_manifest": ontology.metadata.get("fact_manifest", {}),
            "database_tables": db_tables,
            "table_count": int(db_meta.get("table_count", 0)) if isinstance(db_meta, dict) else 0,
            "available_lenses": list(ARCHITECTURE_LENSES.keys()),
            "baits_domains": BAITS_DOMAINS,
        }
        prompt = (
            "Given this parsed architecture ontology (domains, sub-domains, entities, DB tables, "
            "and static facts), estimate and refine:\n"
            "1) 'lenses': which TOGAF BAITS lenses are applicable (primary, secondary, "
            "not_applicable) with a short rationale.\n"
            "2) 'domain_estimates': refined list of {domain_name, sub_domains, services, "
            "microservices, baits_domain, architectural_style, rationale} grouping related modules "
            "into coherent domains, sub-domains, services, and microservices.\n"
            "3) 'entity_tiers': map of entity_id -> semantic tier (Frontend UI, Backend Service, "
            "API Gateway, Event Broker / Consumer, Data Repository, Database, AI / Agent Pipeline, "
            "Security Control, Infrastructure / DevOps).\n"
            "Return ONLY valid JSON with keys 'lenses', 'domain_estimates', and 'entity_tiers'.\n\n"
            + json.dumps(summary_payload, indent=2)
        )
        try:
            raw = llm_provider.complete(
                prompt=prompt,
                system_prompt="You are a principal architect classifying TOGAF BAITS views and domains.",
                config=llm_config,
            ).strip()
            cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.DOTALL)
            parsed = json.loads(cleaned)
            if isinstance(parsed, dict):
                entity_tiers = _apply_llm_lens_classification(parsed, lenses, ontology, llm_provider.name)
                domain_estimates = _apply_llm_domain_estimates(
                    parsed, domain_estimates, ontology, llm_provider.name
                )
                used_llm = True
        except Exception:
            used_llm = False

    return {
        "category": "TOGAF BAITS",
        "categories": list(BAITS_DOMAINS),
        "classified_by": f"llm:{llm_provider.name}" if used_llm and llm_provider else "static_heuristic",
        "applicable_count": sum(1 for item in lenses if item["applicable"]),
        "total_lenses": len(lenses),
        "lenses": lenses,
        "domain_estimates": domain_estimates,
        "entity_tiers": entity_tiers,
    }
