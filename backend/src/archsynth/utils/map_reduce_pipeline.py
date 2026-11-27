"""Two-Stage Map-Reduce LLM architecture synthesis from compressed service boundaries."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from pydantic import BaseModel, Field

from archsynth.domain.models import IngestedArtifact
from archsynth.domain.ontology import (
    ArchitectureOntology,
    BusinessTerm,
    OntologyEntity,
    OntologyEntityKind,
    OntologyRelation,
    RelationPredicate,
    slugify_id,
)
from archsynth.plugins.base import LLMProviderPlugin
from archsynth.utils.domain_clustering import (
    RepositoryBoundaryMap,
    ServiceBoundaryPacket,
    cluster_repository_boundaries,
)

STAGE1_MAP_SYSTEM_PROMPT = (
    "You are a software architect analyzing ONE bounded microservice from stripped public interfaces, "
    "API contracts, README/ADRs, and infrastructure manifests (never raw function bodies). "
    "Return ONLY strict JSON with keys: "
    "'core_business_problem' (string), 'exposed_apis' (string[]), 'published_events' (string[]), "
    "'consumed_apis' (string[]), 'subscribed_events' (string[]), 'owned_data_entities' (string[])."
)

STAGE2_REDUCE_SYSTEM_PROMPT = (
    "You are a principal enterprise architect synthesizing a system-wide architecture from Stage-1 "
    "per-service JSON summaries and root README/ADR context (no raw source code). "
    "Return ONLY strict JSON with keys: "
    "'system_purpose' (string), 'entities' (list of {name, kind, description, technology}), "
    "'relations' (list of {source, target, predicate, description, protocol}), "
    "and 'business_terms' (list of {term, definition})."
)


class ServiceDomainSummary(BaseModel):
    """Strict Stage-1 Map output schema for a single bounded microservice / domain."""

    service_id: str
    service_name: str
    boundary_path: str = ""
    boundary_signals: List[str] = Field(default_factory=list)
    technology: str = ""
    core_business_problem: str = ""
    exposed_apis: List[str] = Field(default_factory=list)
    published_events: List[str] = Field(default_factory=list)
    consumed_apis: List[str] = Field(default_factory=list)
    subscribed_events: List[str] = Field(default_factory=list)
    owned_data_entities: List[str] = Field(default_factory=list)
    depends_on_services: List[str] = Field(default_factory=list)
    anchor_docs: List[str] = Field(default_factory=list)
    internal_coupling_ratio: float = 1.0


def _safe_parse_json(raw: str) -> Any:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.DOTALL)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        return None


def _default_business_problem(packet: ServiceBoundaryPacket) -> str:
    for d in packet.digests:
        if d.role in {"anchor_doc", "api_contract"} and d.summary_text:
            return d.summary_text[:240]
    for d in packet.digests:
        if d.summary_text:
            return d.summary_text[:240]
    parts: List[str] = [f"{packet.service_name} ({packet.technology or 'service'})"]
    if packet.exposed_apis:
        parts.append(f"exposes {len(packet.exposed_apis)} public API(s)")
    if packet.owned_data_entities:
        parts.append(f"owns data entities ({', '.join(packet.owned_data_entities[:4])})")
    return " ".join(parts) + "."


def _merge_str_lists(base: List[str], extra: Any) -> List[str]:
    merged = list(base)
    if isinstance(extra, list):
        for item in extra:
            text = str(item).strip()
            if text and text not in merged:
                merged.append(text)
    return merged[:20]


def run_stage1_map_summaries(
    boundary_map: RepositoryBoundaryMap,
    llm_provider: Optional[LLMProviderPlugin] = None,
    llm_config: Optional[Dict[str, Any]] = None,
) -> List[ServiceDomainSummary]:
    """Stage 1 (Map): Summarize each bounded service independently from stripped interfaces & anchors."""
    stage1_cfg = dict(llm_config or {})
    if stage1_cfg.get("stage1_model"):
        stage1_cfg["model"] = stage1_cfg["stage1_model"]

    summaries: List[ServiceDomainSummary] = []
    for packet in boundary_map.services:
        llm_data: Dict[str, Any] = {}
        if llm_provider is not None and packet.digests:
            prompt = (
                f"Summarize this single microservice boundary into strict JSON:\n\n"
                f"{packet.render_stage1_context()}"
            )
            raw = llm_provider.complete(
                prompt=prompt,
                system_prompt=STAGE1_MAP_SYSTEM_PROMPT,
                config=stage1_cfg,
            )
            parsed = _safe_parse_json(raw)
            if isinstance(parsed, dict):
                llm_data = parsed

        problem = str(llm_data.get("core_business_problem") or "").strip() or _default_business_problem(
            packet
        )
        summaries.append(
            ServiceDomainSummary(
                service_id=packet.service_id,
                service_name=packet.service_name,
                boundary_path=packet.boundary_path,
                boundary_signals=packet.boundary_signals,
                technology=packet.technology,
                core_business_problem=problem,
                exposed_apis=_merge_str_lists(packet.exposed_apis, llm_data.get("exposed_apis")),
                published_events=_merge_str_lists(packet.published_events, llm_data.get("published_events")),
                consumed_apis=_merge_str_lists(packet.consumed_apis, llm_data.get("consumed_apis")),
                subscribed_events=_merge_str_lists(
                    packet.subscribed_events, llm_data.get("subscribed_events")
                ),
                owned_data_entities=_merge_str_lists(
                    packet.owned_data_entities, llm_data.get("owned_data_entities")
                ),
                depends_on_services=packet.depends_on_services,
                anchor_docs=packet.anchor_docs,
                internal_coupling_ratio=packet.internal_coupling_ratio,
            )
        )
    return summaries


def _populate_ontology_from_stage1(
    ontology: ArchitectureOntology,
    root_system_id: str,
    summaries: Sequence[ServiceDomainSummary],
) -> None:
    """Materialize clean domain-level services, public APIs, owned data stores, and event links."""
    svc_id_by_name: Dict[str, str] = {}

    for svc in summaries:
        cont_id = slugify_id("cont", svc.service_name)
        svc_id_by_name[svc.service_name.lower()] = cont_id
        ontology.upsert_entity(
            OntologyEntity(
                id=cont_id,
                name=svc.service_name,
                kind=OntologyEntityKind.CONTAINER,
                description=svc.core_business_problem,
                technology=svc.technology or "Service",
                parent_id=root_system_id,
                attributes={
                    "boundary_path": svc.boundary_path,
                    "boundary_signals": svc.boundary_signals,
                    "internal_coupling_ratio": svc.internal_coupling_ratio,
                },
                provenance=svc.anchor_docs[:3] or [svc.boundary_path or "root"],
                tags=["bounded-context", "map-reduce"],
                confidence=0.94,
            )
        )
        ontology.upsert_relation(
            OntologyRelation(
                id=f"rel-{cont_id}-partof-{root_system_id}",
                source_id=cont_id,
                target_id=root_system_id,
                predicate=RelationPredicate.PART_OF,
                provenance=[svc.boundary_path or "root"],
            )
        )

        # Exposed public interfaces (grouped cleanly up to 5 primary contracts per service)
        for api in svc.exposed_apis[:5]:
            iface_id = slugify_id("iface", f"{svc.service_name}-{api[:32]}")
            ontology.upsert_entity(
                OntologyEntity(
                    id=iface_id,
                    name=api[:56],
                    kind=OntologyEntityKind.INTERFACE,
                    description=f"Public interface exposed by {svc.service_name}.",
                    technology="gRPC"
                    if api.startswith("gRPC")
                    else ("GraphQL" if api.startswith("GraphQL") else "HTTP/REST"),
                    parent_id=cont_id,
                    provenance=[svc.boundary_path or "root"],
                    confidence=0.92,
                )
            )
            ontology.upsert_relation(
                OntologyRelation(
                    id=f"rel-{cont_id}-exposes-{iface_id}",
                    source_id=cont_id,
                    target_id=iface_id,
                    predicate=RelationPredicate.EXPOSES,
                    protocol="HTTPS",
                    provenance=[svc.boundary_path or "root"],
                )
            )

        # Owned data stores / tables
        for entity_name in svc.owned_data_entities[:6]:
            data_id = slugify_id("data", entity_name)
            ontology.upsert_entity(
                OntologyEntity(
                    id=data_id,
                    name=entity_name,
                    kind=OntologyEntityKind.DATA_ASSET,
                    description=f"Data entity/store owned by {svc.service_name}.",
                    technology="Database / Store",
                    parent_id=root_system_id,
                    provenance=[svc.boundary_path or "root"],
                    tags=["data-ownership"],
                    confidence=0.93,
                )
            )
            ontology.upsert_relation(
                OntologyRelation(
                    id=f"rel-{cont_id}-persists-{data_id}",
                    source_id=cont_id,
                    target_id=data_id,
                    predicate=RelationPredicate.PERSISTS_IN,
                    provenance=[svc.boundary_path or "root"],
                )
            )

        # Published / subscribed events
        for topic in svc.published_events[:4]:
            ev_id = slugify_id("data", f"event-{topic}")
            ontology.upsert_entity(
                OntologyEntity(
                    id=ev_id,
                    name=f"Event: {topic}",
                    kind=OntologyEntityKind.DATA_ASSET,
                    description=f"Domain event/topic `{topic}` published by {svc.service_name}.",
                    technology="Event Stream",
                    parent_id=root_system_id,
                    provenance=[svc.boundary_path or "root"],
                    tags=["event-stream"],
                )
            )
            ontology.upsert_relation(
                OntologyRelation(
                    id=f"rel-{cont_id}-pub-{ev_id}",
                    source_id=cont_id,
                    target_id=ev_id,
                    predicate=RelationPredicate.WRITES_TO,
                    protocol="Async",
                    provenance=[svc.boundary_path or "root"],
                )
            )
        for topic in svc.subscribed_events[:4]:
            ev_id = slugify_id("data", f"event-{topic}")
            ontology.upsert_entity(
                OntologyEntity(
                    id=ev_id,
                    name=f"Event: {topic}",
                    kind=OntologyEntityKind.DATA_ASSET,
                    description=f"Domain event/topic `{topic}` consumed by {svc.service_name}.",
                    technology="Event Stream",
                    parent_id=root_system_id,
                    provenance=[svc.boundary_path or "root"],
                    tags=["event-stream"],
                )
            )
            ontology.upsert_relation(
                OntologyRelation(
                    id=f"rel-{cont_id}-reads-{ev_id}",
                    source_id=cont_id,
                    target_id=ev_id,
                    predicate=RelationPredicate.READS_FROM,
                    protocol="Async",
                    provenance=[svc.boundary_path or "root"],
                )
            )

    # Cross-service dependency edges
    for svc in summaries:
        src_id = svc_id_by_name.get(svc.service_name.lower())
        if not src_id:
            continue
        for dep_name in svc.depends_on_services:
            dst_id = svc_id_by_name.get(dep_name.lower())
            if dst_id and dst_id != src_id:
                ontology.upsert_relation(
                    OntologyRelation(
                        id=f"rel-{src_id}-calls-{dst_id}",
                        source_id=src_id,
                        target_id=dst_id,
                        predicate=RelationPredicate.USES,
                        description=f"{svc.service_name} depends on {dep_name}",
                        provenance=[svc.boundary_path or "root"],
                    )
                )


def _apply_stage2_reduce_json(
    ontology: ArchitectureOntology,
    root_system_id: str,
    extracted: Dict[str, Any],
    provider_name: str,
) -> None:
    if extracted.get("system_purpose") and not ontology.description:
        ontology.description = str(extracted["system_purpose"])[:400]

    name_to_id = {e.name.lower(): e.id for e in ontology.entities}
    for item in extracted.get("entities", []) or []:
        if not isinstance(item, dict) or not item.get("name"):
            continue
        try:
            kind = OntologyEntityKind(str(item.get("kind", "container")).lower())
        except ValueError:
            kind = OntologyEntityKind.CONTAINER
        ent = ontology.upsert_entity(
            OntologyEntity(
                id=slugify_id(kind.value[:4], str(item["name"])),
                name=str(item["name"]),
                kind=kind,
                description=str(item.get("description", "")),
                technology=str(item.get("technology", "")),
                parent_id=None if kind == OntologyEntityKind.ACTOR else root_system_id,
                provenance=[f"llm-reduce:{provider_name}"],
                confidence=0.88,
            )
        )
        name_to_id[ent.name.lower()] = ent.id

    for rel in extracted.get("relations", []) or []:
        if not isinstance(rel, dict):
            continue
        src_id = name_to_id.get(str(rel.get("source", "")).lower())
        dst_id = name_to_id.get(str(rel.get("target", "")).lower())
        if not src_id or not dst_id or src_id == dst_id:
            continue
        try:
            pred = RelationPredicate(str(rel.get("predicate", "uses")).lower())
        except ValueError:
            pred = RelationPredicate.USES
        ontology.upsert_relation(
            OntologyRelation(
                id=f"rel-{src_id}-{pred.value}-{dst_id}",
                source_id=src_id,
                target_id=dst_id,
                predicate=pred,
                description=str(rel.get("description", "")),
                protocol=str(rel.get("protocol", "")),
                provenance=[f"llm-reduce:{provider_name}"],
            )
        )

    for term in extracted.get("business_terms", []) or []:
        if not isinstance(term, dict) or not term.get("term"):
            continue
        ontology.upsert_term(
            BusinessTerm(
                id=slugify_id("term", str(term["term"])),
                term=str(term["term"]),
                definition=str(term.get("definition", "")),
                source=f"llm-reduce:{provider_name}",
            )
        )


def run_two_stage_map_reduce(
    project_name: str,
    artifacts: Sequence[IngestedArtifact],
    ontology: ArchitectureOntology,
    root_system_id: str,
    llm_provider: Optional[LLMProviderPlugin] = None,
    llm_config: Optional[Dict[str, Any]] = None,
    images_base64: Optional[List[Tuple[str, str]]] = None,
) -> Dict[str, Any]:
    """Execute full Two-Stage Map-Reduce: Boundary Cluster -> Stage-1 JSON -> Stage-2 Synthesis."""
    boundary_map = cluster_repository_boundaries(project_name, artifacts)
    stage1_summaries = run_stage1_map_summaries(
        boundary_map=boundary_map,
        llm_provider=llm_provider,
        llm_config=llm_config,
    )

    # Anchor root system purpose from root README / ADRs before Stage 2
    if not ontology.description and boundary_map.root_anchors:
        for anchor in boundary_map.root_anchors:
            if anchor.summary_text:
                ontology.description = anchor.summary_text[:340]
                break

    _populate_ontology_from_stage1(ontology, root_system_id, stage1_summaries)

    # Stage 2 (Reduce): Feed ONLY Stage-1 JSON summaries + root business anchors (NEVER raw code!)
    if llm_provider is not None and (stage1_summaries or boundary_map.root_anchors or images_base64):
        stage2_payload = {
            "project_name": project_name,
            "business_anchors": [
                {"path": a.path, "summary": a.summary_text} for a in boundary_map.root_anchors[:5]
            ],
            "service_summaries": [s.model_dump() for s in stage1_summaries],
            "data_ownership": boundary_map.data_ownership_map,
        }
        stage2_prompt = (
            "Synthesize the system-wide domain architecture from these Stage-1 service JSON summaries:\n\n"
            + json.dumps(stage2_payload, indent=2)
        )
        raw = llm_provider.complete(
            prompt=stage2_prompt,
            system_prompt=STAGE2_REDUCE_SYSTEM_PROMPT,
            config=llm_config,
            images_base64=images_base64,
        )
        parsed = _safe_parse_json(raw)
        if isinstance(parsed, dict):
            _apply_stage2_reduce_json(ontology, root_system_id, parsed, llm_provider.name)

    return {
        "pipeline": "two_stage_map_reduce",
        "total_files_scanned": boundary_map.total_files_scanned,
        "noise_files_filtered": boundary_map.noise_files_filtered,
        "compression_ratio": boundary_map.compression_ratio,
        "anchor_artifacts": [a.path for a in boundary_map.root_anchors],
        "service_count": len(stage1_summaries),
        "data_ownership": boundary_map.data_ownership_map,
        "services": [s.model_dump() for s in stage1_summaries],
    }
