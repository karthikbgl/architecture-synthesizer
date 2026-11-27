"""Role-based Architecture Lens profiles (Solution, Enterprise, Security, Data, Information, Cloud)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from archsynth.domain.models import DiagramStyleConfig
from archsynth.domain.ontology import ArchitectureOntology, OntologyEntityKind

ARCHITECTURE_LENSES: Dict[str, Dict[str, Any]] = {
    "solution_architect": {
        "id": "solution_architect",
        "title": "Solution Architect",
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
        "title": "Enterprise Architect",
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
        "title": "Security Architect",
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
        "title": "Data Architect",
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
        "title": "Information Architect",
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
        "title": "Cloud & Platform Architect",
        "tagline": "Runtime topology, containers, protocols, resilience & observability",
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
            "Deployable workloads & container topology",
            "Network protocols and service interfaces",
            "Observability, SLIs & resilience controls",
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
