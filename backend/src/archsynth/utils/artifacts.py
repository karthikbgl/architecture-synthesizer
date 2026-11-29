"""Generates human-readable architecture artifacts (Mermaid diagram, Blueprint MD, Graph IR)."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from archsynth.domain.models import DiagramStyleConfig
from archsynth.domain.ontology import ArchitectureOntology, OntologyEntity, OntologyEntityKind
from archsynth.utils.architecture_lenses import build_lens_insights

FRAMEWORK_DISPLAY_NAMES: Dict[str, str] = {
    "c4": "C4 Model (Context / Container / Component)",
    "togaf": "TOGAF ADM (Business / Application / Data / Technology)",
    "bian": "BIAN Banking Service Landscape",
    "finos_calm": "FINOS CALM (Financial Services Trust Zones)",
    "archimate": "ArchiMate 3.2 Enterprise Layered View",
    "fsi_payments": "Financial Services Front / Middle / Back Office",
}

FRAMEWORK_LANE_SPECS: Dict[str, Tuple[Tuple[str, Tuple[OntologyEntityKind, ...]], ...]] = {
    "c4": (
        ("People & Actors", (OntologyEntityKind.ACTOR,)),
        ("Software Systems", (OntologyEntityKind.SYSTEM,)),
        ("APIs & Interfaces", (OntologyEntityKind.INTERFACE,)),
        ("Containers & Services", (OntologyEntityKind.CONTAINER,)),
        ("Components & Modules", (OntologyEntityKind.COMPONENT, OntologyEntityKind.DOMAIN)),
        (
            "Data Stores & Controls",
            (OntologyEntityKind.DATA_ASSET, OntologyEntityKind.CONTROL, OntologyEntityKind.METRIC),
        ),
    ),
    "togaf": (
        ("Business Architecture", (OntologyEntityKind.ACTOR, OntologyEntityKind.DOMAIN)),
        ("APIs & Integration Interfaces", (OntologyEntityKind.INTERFACE,)),
        (
            "Application Architecture",
            (
                OntologyEntityKind.SYSTEM,
                OntologyEntityKind.CONTAINER,
                OntologyEntityKind.COMPONENT,
            ),
        ),
        ("Data Architecture", (OntologyEntityKind.DATA_ASSET,)),
        ("Technology & Governance", (OntologyEntityKind.CONTROL, OntologyEntityKind.METRIC)),
    ),
    "bian": (
        ("Channels & Touchpoints", (OntologyEntityKind.ACTOR, OntologyEntityKind.INTERFACE)),
        (
            "BIAN Service Domains & Execution",
            (
                OntologyEntityKind.SYSTEM,
                OntologyEntityKind.CONTAINER,
                OntologyEntityKind.COMPONENT,
                OntologyEntityKind.DOMAIN,
            ),
        ),
        ("Information & Ledger Records", (OntologyEntityKind.DATA_ASSET,)),
        ("Risk, Compliance & Controls", (OntologyEntityKind.CONTROL, OntologyEntityKind.METRIC)),
    ),
    "finos_calm": (
        ("External Actors (DMZ)", (OntologyEntityKind.ACTOR,)),
        ("Ingress & Interfaces (Perimeter)", (OntologyEntityKind.INTERFACE,)),
        (
            "Core Services & Workloads (App Zone)",
            (
                OntologyEntityKind.SYSTEM,
                OntologyEntityKind.CONTAINER,
                OntologyEntityKind.COMPONENT,
                OntologyEntityKind.DOMAIN,
            ),
        ),
        (
            "Regulated Data & CALM Controls (Vault)",
            (OntologyEntityKind.DATA_ASSET, OntologyEntityKind.CONTROL, OntologyEntityKind.METRIC),
        ),
    ),
    "archimate": (
        (
            "Stakeholders & Motivation",
            (OntologyEntityKind.ACTOR, OntologyEntityKind.CONTROL, OntologyEntityKind.METRIC),
        ),
        ("Business & Domain Layer", (OntologyEntityKind.DOMAIN, OntologyEntityKind.SYSTEM)),
        ("Application Interfaces & APIs", (OntologyEntityKind.INTERFACE,)),
        (
            "Application Containers & Components",
            (OntologyEntityKind.CONTAINER, OntologyEntityKind.COMPONENT),
        ),
        ("Data & Technology Layer", (OntologyEntityKind.DATA_ASSET,)),
    ),
    "fsi_payments": (
        ("Front Office & Client Channels", (OntologyEntityKind.ACTOR, OntologyEntityKind.INTERFACE)),
        ("Middle Office (Order, Risk & Routing)", (OntologyEntityKind.SYSTEM, OntologyEntityKind.CONTAINER)),
        (
            "Back Office (Settlement, Core & Ledger)",
            (OntologyEntityKind.COMPONENT, OntologyEntityKind.DOMAIN, OntologyEntityKind.DATA_ASSET),
        ),
        ("Regulatory, Audit & Controls", (OntologyEntityKind.CONTROL, OntologyEntityKind.METRIC)),
    ),
}


def _safe_mermaid_id(raw: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", raw)
    return f"n_{cleaned}" if cleaned and cleaned[0].isdigit() else (cleaned or "node")


def _safe_mermaid_label(text: str) -> str:
    return text.replace('"', "'").replace("\n", " ").strip()[:60]


def _mermaid_node_line(mid: str, ent: OntologyEntity, show_tech: bool) -> str:
    tech = f" ({ent.technology})" if (show_tech and ent.technology) else ""
    label = _safe_mermaid_label(f"{ent.name}{tech}")
    if ent.kind == OntologyEntityKind.DATA_ASSET:
        return f'    {mid}[("{label}")]'
    if ent.kind == OntologyEntityKind.ACTOR:
        return f'    {mid}(["{label}"])'
    if ent.kind == OntologyEntityKind.CONTROL:
        return f'    {mid}{{{{"{label}"}}}}'
    return f'    {mid}["{label}"]'


def _lane_for_entity(framework: str, kind: OntologyEntityKind) -> str:
    specs = FRAMEWORK_LANE_SPECS.get(framework, FRAMEWORK_LANE_SPECS["c4"])
    for lane_name, kinds in specs:
        if kind in kinds:
            return lane_name
    return specs[-1][0]


def _select_mermaid_entities(
    entities: List[OntologyEntity],
    relations: List[Any],
    detail_level: str,
) -> Tuple[List[OntologyEntity], Dict[str, str]]:
    """Keep diagrams readable by capping low-level clutter in simple/balanced modes."""
    if detail_level == "detailed":
        return entities, {}

    max_total = 12 if detail_level == "simple" else 24
    max_per_kind = 3 if detail_level == "simple" else 6
    if len(entities) <= max_total:
        return entities, {}

    kind_priority = {
        OntologyEntityKind.SYSTEM: 5,
        OntologyEntityKind.ACTOR: 4,
        OntologyEntityKind.DATA_ASSET: 4,
        OntologyEntityKind.INTERFACE: 3,
        OntologyEntityKind.CONTAINER: 3,
        OntologyEntityKind.CONTROL: 2,
        OntologyEntityKind.DOMAIN: 2,
        OntologyEntityKind.COMPONENT: 1,
        OntologyEntityKind.METRIC: 1,
    }
    degree: Dict[str, int] = {}
    for rel in relations:
        if getattr(rel.predicate, "value", "") == "part_of":
            continue
        degree[rel.source_id] = degree.get(rel.source_id, 0) + 1
        degree[rel.target_id] = degree.get(rel.target_id, 0) + 1

    ranked = sorted(
        entities,
        key=lambda e: (
            -(4 if e.certified else 0) - kind_priority.get(e.kind, 1) - degree.get(e.id, 0),
            e.name.lower(),
        ),
    )

    kept: List[OntologyEntity] = []
    per_kind_count: Dict[OntologyEntityKind, int] = {}
    overflow_by_kind: Dict[OntologyEntityKind, List[OntologyEntity]] = {}

    for ent in ranked:
        cur = per_kind_count.get(ent.kind, 0)
        if len(kept) < max_total and cur < max_per_kind:
            kept.append(ent)
            per_kind_count[ent.kind] = cur + 1
        else:
            overflow_by_kind.setdefault(ent.kind, []).append(ent)

    remap: Dict[str, str] = {}
    for kind, hidden_items in overflow_by_kind.items():
        if not hidden_items:
            continue
        grp_id = f"grp_{kind.value}"
        label_kind = kind.value.replace("_", " ").title()
        kept.append(
            OntologyEntity(
                id=grp_id,
                name=f"+{len(hidden_items)} {label_kind}s",
                kind=kind,
                technology="Grouped",
            )
        )
        for item in hidden_items:
            remap[item.id] = grp_id

    return kept, remap


def _emit_mermaid_edges(
    relations: List[Any],
    id_map: Dict[str, str],
    remap: Dict[str, str],
    cfg: DiagramStyleConfig,
) -> List[str]:
    """Emit deduplicated Mermaid edge lines while filtering noisy containment clutter."""
    non_part_of_exists = any(r.predicate.value != "part_of" for r in relations)
    seen_pairs: set[Tuple[str, str]] = set()
    max_edges = 18 if cfg.detail_level == "simple" else (36 if cfg.detail_level == "balanced" else 200)
    edge_lines: List[str] = []
    for rel in relations:
        if cfg.detail_level != "detailed" and non_part_of_exists and rel.predicate.value == "part_of":
            continue
        src = id_map.get(remap.get(rel.source_id, rel.source_id))
        dst = id_map.get(remap.get(rel.target_id, rel.target_id))
        if not src or not dst or src == dst or (src, dst) in seen_pairs:
            continue
        seen_pairs.add((src, dst))
        if cfg.show_edge_labels:
            edge_label = _safe_mermaid_label(rel.predicate.value.replace("_", " "))
            edge_lines.append(f"  {src} -->|{edge_label}| {dst}")
        else:
            edge_lines.append(f"  {src} --> {dst}")
        if len(edge_lines) >= max_edges:
            break
    return edge_lines


def generate_mermaid_diagram(
    ontology: ArchitectureOntology,
    diagram_config: Optional[DiagramStyleConfig] = None,
) -> str:
    """Render the canonical architecture ontology as a clean, framework-structured Mermaid diagram."""
    cfg = diagram_config or DiagramStyleConfig()
    direction = "TD" if cfg.layout_direction == "TB" else "LR"
    lines: List[str] = [f"flowchart {direction}"]

    raw_entities = [
        e for e in ontology.entities if cfg.show_controls_overlay or e.kind != OntologyEntityKind.CONTROL
    ]
    if not raw_entities:
        lines.append(f'  root["{_safe_mermaid_label(ontology.project_name)}"]')
        return "\n".join(lines)

    entities, remap = _select_mermaid_entities(raw_entities, ontology.relations, cfg.detail_level)

    specs = FRAMEWORK_LANE_SPECS.get(cfg.framework, FRAMEWORK_LANE_SPECS["c4"])
    groups: Dict[str, List[OntologyEntity]] = {lane_name: [] for lane_name, _ in specs}
    for ent in entities:
        groups[_lane_for_entity(cfg.framework, ent.kind)].append(ent)

    id_map: Dict[str, str] = {}
    for group_title, members in groups.items():
        if not members:
            continue
        if cfg.show_trust_boundaries:
            sub_id = _safe_mermaid_id(group_title.lower())
            lines.append(f'  subgraph {sub_id}["{group_title}"]')
        for ent in members:
            mid = _safe_mermaid_id(ent.id)
            id_map[ent.id] = mid
            lines.append(_mermaid_node_line(mid, ent, cfg.show_technology_badges))
        if cfg.show_trust_boundaries:
            lines.append("  end")

    lines.extend(_emit_mermaid_edges(ontology.relations, id_map, remap, cfg))
    return "\n".join(lines)


def generate_application_summary(
    ontology: ArchitectureOntology,
    architecture_lens: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Synthesize a plain-English summary of what the application does from read code and docs."""
    actors = [e for e in ontology.entities if e.kind == OntologyEntityKind.ACTOR]
    systems = [e for e in ontology.entities if e.kind == OntologyEntityKind.SYSTEM]
    containers = [e for e in ontology.entities if e.kind == OntologyEntityKind.CONTAINER]
    components = [
        e for e in ontology.entities if e.kind in {OntologyEntityKind.COMPONENT, OntologyEntityKind.DOMAIN}
    ]
    interfaces = [e for e in ontology.entities if e.kind == OntologyEntityKind.INTERFACE]
    data_assets = [e for e in ontology.entities if e.kind == OntologyEntityKind.DATA_ASSET]
    controls = [e for e in ontology.entities if e.kind == OntologyEntityKind.CONTROL]

    tech_stack = sorted(
        {
            e.technology.strip()
            for e in ontology.entities
            if e.technology
            and e.technology.strip() not in {"Unspecified", "Documentation Module", "Component"}
        }
    )

    actor_phrase = (
        f"serves {', '.join(e.name for e in actors[:4])}"
        if actors
        else "provides software services and capabilities"
    )
    service_names = [e.name for e in (containers + components)[:5]]
    service_phrase = (
        f"through core modules including {', '.join(service_names)}"
        if service_names
        else f"centered around {ontology.project_name}"
    )
    data_phrase = (
        f", persisting and managing data in {', '.join(e.name for e in data_assets[:4])}"
        if data_assets
        else ""
    )
    iface_phrase = (
        f", exposing interfaces such as {', '.join(e.name for e in interfaces[:4])}" if interfaces else ""
    )
    control_phrase = (
        f" Security and governance are enforced via {', '.join(e.name for e in controls[:5])}."
        if controls
        else ""
    )

    executive_summary = (
        f"{ontology.project_name} {actor_phrase} {service_phrase}{iface_phrase}{data_phrase}.{control_phrase}"
    )

    capabilities: List[str] = []
    if interfaces:
        capabilities.append(
            f"Exposes {len(interfaces)} API/interface endpoint(s): "
            + ", ".join(e.name for e in interfaces[:6])
        )
    if containers:
        capabilities.append(
            f"Runs {len(containers)} service/container workload(s): "
            + ", ".join(e.name for e in containers[:6])
        )
    if components:
        capabilities.append(
            f"Implements {len(components)} code/documented module(s): "
            + ", ".join(e.name for e in components[:6])
        )
    if data_assets:
        capabilities.append(
            f"Manages {len(data_assets)} data store(s)/stream(s): "
            + ", ".join(e.name for e in data_assets[:6])
        )
    if not capabilities:
        capabilities.append(f"Primary software system `{ontology.project_name}` ready for source ingestion.")

    ent_names = {e.id: e.name for e in ontology.entities}
    key_workflows: List[str] = []
    for rel in ontology.relations[:12]:
        src = ent_names.get(rel.source_id, rel.source_id)
        dst = ent_names.get(rel.target_id, rel.target_id)
        pred = rel.predicate.value.replace("_", " ")
        if rel.predicate.value != "part_of":
            proto = f" [{rel.protocol}]" if rel.protocol else ""
            key_workflows.append(f"{src} {pred} {dst}{proto}")

    module_summaries = [
        {
            "name": e.name,
            "kind": e.kind.value,
            "technology": e.technology or "Unspecified",
            "role_summary": e.description
            or f"{e.kind.value.replace('_', ' ').title()} within {ontology.project_name}.",
            "source_files": e.provenance[:3],
        }
        for e in (systems + containers + components + interfaces + data_assets)[:20]
    ]

    code_count = len(ontology.metadata.get("code_files_read") or [])
    doc_count = len(ontology.metadata.get("docs_processed") or [])
    primary_purpose = (
        ontology.description.strip()
        if ontology.description.strip()
        else (
            f"Architecture synthesized from {code_count} code file(s) and {doc_count} document(s) "
            f"describing {ontology.project_name}."
        )
    )

    domain_map = ontology.metadata.get("domain_map")
    summary: Dict[str, Any] = {
        "project_name": ontology.project_name,
        "primary_purpose": primary_purpose,
        "executive_summary": executive_summary,
        "tech_stack": tech_stack,
        "capabilities": capabilities,
        "key_workflows": key_workflows[:10],
        "security_and_compliance": [c.name for c in controls],
        "module_summaries": module_summaries,
    }
    if isinstance(domain_map, dict) and domain_map.get("services"):
        summary["domain_map"] = domain_map
    if architecture_lens:
        summary["lens_id"] = str(architecture_lens["id"])
        summary["lens_title"] = str(architecture_lens["title"])
        summary["lens_tagline"] = str(architecture_lens["tagline"])
        summary["lens_insights"] = build_lens_insights(ontology, architecture_lens)
    return summary


def _blueprint_domain_map_lines(domain_map: Any) -> List[str]:
    if not isinstance(domain_map, dict) or not domain_map.get("services"):
        return []
    pct = int(float(domain_map.get("compression_ratio", 0)) * 100)
    lines: List[str] = [
        "## Structural Boundaries & Bounded Services (Two-Stage Map-Reduce)",
        "",
        f"- **Files Scanned**: {domain_map.get('total_files_scanned', 0)} · "
        f"**Noise Filtered**: {domain_map.get('noise_files_filtered', 0)} · "
        f"**Prompt Compression**: {pct}%",
        "",
        "| Service / Domain | Business Problem | Exposed APIs / Events | Owned Data |",
        "| --- | --- | --- | --- |",
    ]
    for svc in domain_map["services"][:15]:
        apis = ", ".join((svc.get("exposed_apis") or [])[:3] + (svc.get("published_events") or [])[:2])
        data = ", ".join((svc.get("owned_data_entities") or [])[:4])
        prob = str(svc.get("core_business_problem") or "—").replace("|", "/")[:110]
        lines.append(f"| **{svc.get('service_name', 'Service')}** | {prob} | {apis or '—'} | {data or '—'} |")
    lines.append("")
    return lines


def generate_architecture_blueprint(
    ontology: ArchitectureOntology,
    diagram_config: Optional[DiagramStyleConfig] = None,
    architecture_lens: Optional[Dict[str, Any]] = None,
) -> str:
    """Render a structured Markdown Architecture Specification Blueprint."""
    cfg = diagram_config or DiagramStyleConfig()
    fw_label = FRAMEWORK_DISPLAY_NAMES.get(cfg.framework, cfg.framework.upper())
    app_summary = generate_application_summary(ontology, architecture_lens=architecture_lens)
    lens_suffix = f" ({architecture_lens['title']} Lens)" if architecture_lens else ""
    lines: List[str] = [
        f"# Architecture Blueprint: {ontology.project_name}{lens_suffix}",
        "",
        f"> Ontology v{ontology.version} (`{ontology.engine}`) · Visual Framework: **{fw_label}**.",
        "",
        "## What This Application Does",
        "",
        app_summary["executive_summary"],
        "",
    ]
    if architecture_lens and app_summary.get("lens_insights"):
        lines.extend(
            [
                f"## {architecture_lens['title']} Lens Highlights",
                "",
                *(f"- {item}" for item in app_summary["lens_insights"]),
                "",
            ]
        )
    if ontology.description:
        lines.extend([ontology.description, ""])

    lines.extend(_blueprint_domain_map_lines(ontology.metadata.get("domain_map")))

    read_profile = ontology.metadata.get("read_profile")
    if isinstance(read_profile, dict) and read_profile.get("total_artifacts"):
        rec_std = str(read_profile.get("recommended_output_target", "calm")).upper()
        lines.extend(
            [
                "## Information Read Summary",
                f"- **Total Artifacts Read**: {read_profile.get('total_artifacts', 0)}",
                f"- **Dominant Read Channel**: `{read_profile.get('dominant_channel', 'hybrid')}`",
                f"- **Recommended Standard**: `{rec_std}`",
                "",
            ]
        )

    section_kinds = [
        ("Actors & Users", {OntologyEntityKind.ACTOR}),
        ("Systems & Containers", {OntologyEntityKind.SYSTEM, OntologyEntityKind.CONTAINER}),
        ("Components & Capabilities", {OntologyEntityKind.COMPONENT, OntologyEntityKind.DOMAIN}),
        ("Interfaces & APIs", {OntologyEntityKind.INTERFACE}),
        ("Data Assets & Stores", {OntologyEntityKind.DATA_ASSET}),
        ("Security & Governance Controls", {OntologyEntityKind.CONTROL}),
    ]
    for title, kinds in section_kinds:
        matched = [e for e in ontology.entities if e.kind in kinds]
        if not matched:
            continue
        lines.extend(
            [
                f"## {title}",
                "",
                "| Name | Kind | Technology | Description |",
                "| --- | --- | --- | --- |",
            ]
        )
        for ent in matched:
            desc = (ent.description or "—").replace("|", "/").replace("\n", " ")[:140]
            tech = (ent.technology or "—").replace("|", "/")
            lines.append(f"| **{ent.name}** | `{ent.kind.value}` | {tech} | {desc} |")
        lines.append("")

    if ontology.relations:
        ent_names = {e.id: e.name for e in ontology.entities}
        lines.extend(
            [
                "## Architecture Relationships",
                "",
                "| Source | Relationship | Target | Protocol |",
                "| --- | --- | --- | --- |",
            ]
        )
        for rel in ontology.relations[:40]:
            src = ent_names.get(rel.source_id, rel.source_id)
            dst = ent_names.get(rel.target_id, rel.target_id)
            pred = rel.predicate.value.replace("_", " ")
            lines.append(f"| {src} | `{pred}` | {dst} | {rel.protocol or '—'} |")
        lines.append("")

    if ontology.business_terms:
        lines.extend(["## Business Glossary", ""])
        for term in ontology.business_terms[:25]:
            badge = " _(certified)_" if term.certified else ""
            lines.append(f"- **{term.term}**{badge}: {term.definition}")
        lines.append("")

    lines.extend(
        [
            f"## Architecture Diagram ({fw_label})",
            "",
            "```mermaid",
            generate_mermaid_diagram(ontology, diagram_config=cfg),
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def build_architecture_artifacts(
    ontology: ArchitectureOntology,
    diagram_config: Optional[DiagramStyleConfig] = None,
    architecture_lens: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build structured diagram graph IR, Mermaid source, and Markdown blueprint for UI & export."""
    cfg = diagram_config or DiagramStyleConfig()
    bundle: Dict[str, Any] = {
        "diagram_config": cfg.model_dump(),
        "application_summary": generate_application_summary(ontology, architecture_lens=architecture_lens),
        "mermaid_diagram": generate_mermaid_diagram(ontology, diagram_config=cfg),
        "markdown_blueprint": generate_architecture_blueprint(
            ontology, diagram_config=cfg, architecture_lens=architecture_lens
        ),
        "graph_nodes": [
            {
                "id": e.id,
                "name": e.name,
                "kind": e.kind.value,
                "technology": e.technology,
                "description": e.description,
                "parent_id": e.parent_id,
                "certified": e.certified,
                "provenance": e.provenance[:3],
                "code_evidence": e.code_evidence[:6],
                "doc_evidence": e.doc_evidence[:6],
                "drift_status": e.drift_status.value,
                "metadata": e.attributes,
            }
            for e in ontology.entities
        ],
        "graph_edges": [
            {
                "id": r.id,
                "source_id": r.source_id,
                "target_id": r.target_id,
                "predicate": r.predicate.value,
                "protocol": r.protocol,
                "code_evidence": r.code_evidence[:4],
                "doc_evidence": r.doc_evidence[:4],
                "drift_status": r.drift_status.value,
            }
            for r in ontology.relations
        ],
    }
    if ontology.metadata.get("drift_report"):
        bundle["drift_report"] = ontology.metadata["drift_report"]
    if ontology.metadata.get("fact_manifest"):
        bundle["fact_manifest"] = ontology.metadata["fact_manifest"]
    if architecture_lens:
        bundle["architecture_lens"] = architecture_lens
    return bundle
