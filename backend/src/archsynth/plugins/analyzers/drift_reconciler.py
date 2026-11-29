"""Stage-4 deterministic Architecture Drift Reconciler, Cross-Layer Stitcher & Verification Guardrail."""

from __future__ import annotations

import re
from typing import Dict, List, Set

from archsynth.domain.ontology import (
    ArchitectureDriftReport,
    ArchitectureOntology,
    DriftFinding,
    DriftStatus,
    OntologyEntity,
    OntologyEntityKind,
    OntologyRelation,
    RelationPredicate,
    resolve_drift_status,
)
from archsynth.plugins.analyzers.doc_contract_parser import DocReconciliationContext
from archsynth.plugins.analyzers.fact_manifest import FactManifest

ENDPOINT_NORM_RE = re.compile(r"^(GET|POST|PUT|PATCH|DELETE)\s+(.+)$", flags=re.IGNORECASE)


def _normalize_endpoint_key(name: str) -> str:
    m = ENDPOINT_NORM_RE.match(name.strip())
    if not m:
        return ""
    method = m.group(1).upper()
    path = re.sub(r"\{[^}]+\}|:[A-Za-z0-9_]+", "{}", m.group(2).strip().rstrip("/") or "/")
    return f"{method} {path.lower()}"


def _stitch_outbound_calls(ontology: ArchitectureOntology, manifest: FactManifest) -> int:
    """Match frontend/client outbound HTTP calls against backend route handlers (Cross-Layer Stitching)."""
    if not manifest.outbound_endpoints:
        return 0
    entity_by_path: Dict[str, OntologyEntity] = {}
    endpoints: List[OntologyEntity] = []
    for ent in ontology.entities:
        p = str(ent.attributes.get("path") or "")
        if p:
            entity_by_path[p] = ent
        if ent.kind == OntologyEntityKind.INTERFACE:
            endpoints.append(ent)

    stitched = 0
    for call in manifest.outbound_endpoints[:80]:
        src_file = str(call.get("source_file") or "")
        target_url = str(call.get("target") or "").lower()
        src_ent = entity_by_path.get(src_file)
        if not src_ent or not target_url:
            continue
        for ep in endpoints:
            ep_path = str(ep.attributes.get("path") or "").lower()
            if not ep_path:
                m = ENDPOINT_NORM_RE.match(ep.name)
                ep_path = m.group(2).lower() if m else ""
            cleaned_ep = re.sub(r"\{[^}]+\}", "", ep_path).rstrip("/")
            if cleaned_ep and len(cleaned_ep) >= 4 and cleaned_ep in target_url:
                ev = f"{src_file}:{call.get('line', 1)}"
                ontology.upsert_relation(
                    OntologyRelation(
                        id=f"rel-stitch-{src_ent.id}-{ep.id}",
                        source_id=src_ent.id,
                        target_id=ep.id,
                        predicate=RelationPredicate.USES,
                        protocol="HTTP",
                        description=f"Stitched outbound call to {ep.name}",
                        provenance=[ev],
                        code_evidence=[ev],
                        confidence=0.92,
                    )
                )
                stitched += 1
                break
    return stitched


def _remap_deduped_relations(
    ontology: ArchitectureOntology,
    ent_map: Dict[str, OntologyEntity],
    remap: Dict[str, str],
) -> None:
    deduped_relations: List[OntologyRelation] = []
    seen_rel_keys: Set[tuple[str, str, str]] = set()
    for rel in ontology.relations:
        src = remap.get(rel.source_id, rel.source_id)
        dst = remap.get(rel.target_id, rel.target_id)
        if src == dst:
            continue
        dst_ent = ent_map.get(dst)
        src_ent = ent_map.get(src)
        is_redundant_container_expose = (
            rel.predicate == RelationPredicate.EXPOSES
            and dst_ent is not None
            and bool(dst_ent.parent_id)
            and dst_ent.parent_id != src
            and src_ent is not None
            and src_ent.kind != OntologyEntityKind.COMPONENT
        )
        if is_redundant_container_expose:
            continue
        key = (src, rel.predicate.value, dst)
        if key in seen_rel_keys:
            continue
        seen_rel_keys.add(key)
        rel.source_id = src
        rel.target_id = dst
        deduped_relations.append(rel)
    ontology.relations = deduped_relations


def _merge_matching_endpoints(ontology: ArchitectureOntology) -> None:
    """Deduplicate matching INTERFACE entities across Containers, Components, and Docs."""
    ent_map = ontology.entity_map()
    by_ep_key: Dict[str, List[OntologyEntity]] = {}
    for ent in ontology.entities:
        if ent.kind == OntologyEntityKind.INTERFACE:
            key = _normalize_endpoint_key(ent.name) or ent.name.strip().lower()
            if key:
                by_ep_key.setdefault(key, []).append(ent)

    remap: Dict[str, str] = {}
    to_remove: Set[str] = set()
    for group in by_ep_key.values():
        if len(group) < 2:
            continue

        def _priority(e: OntologyEntity) -> tuple[int, int, int]:
            parent = ent_map.get(e.parent_id or "")
            is_comp_child = 1 if (parent and parent.kind == OntologyEntityKind.COMPONENT) else 0
            has_openapi = 1 if e.attributes.get("openapi_operation") else 0
            return (is_comp_child, has_openapi, len(e.code_evidence))

        ranked = sorted(group, key=_priority, reverse=True)
        canonical = ranked[0]
        canonical.code_evidence = sorted({c for ent in group for c in ent.code_evidence})
        canonical.doc_evidence = sorted({d for ent in group for d in ent.doc_evidence})
        canonical.provenance = sorted({p for ent in group for p in ent.provenance})
        if canonical.code_evidence or canonical.doc_evidence:
            canonical.drift_status = resolve_drift_status(canonical.code_evidence, canonical.doc_evidence)
        for dup in ranked[1:]:
            canonical.description = canonical.description or dup.description
            for k, v in dup.attributes.items():
                canonical.attributes.setdefault(k, v)
            remap[dup.id] = canonical.id
            to_remove.add(dup.id)

    if to_remove:
        ontology.entities = [e for e in ontology.entities if e.id not in to_remove]
        _remap_deduped_relations(ontology, ent_map, remap)


def _verify_llm_claims(ontology: ArchitectureOntology, verified_files: Set[str]) -> None:
    for ent in ontology.entities:
        if ent.attributes.get("llm_inferred") and ent.code_evidence and verified_files:
            valid_refs = [ref for ref in ent.code_evidence if ref.split(":", 1)[0] in verified_files]
            if not valid_refs:
                ent.confidence = min(ent.confidence, 0.45)
                if "unverified_llm_claim" not in ent.tags:
                    ent.tags.append("unverified_llm_claim")
            else:
                ent.code_evidence = valid_refs
        if ent.code_evidence or ent.doc_evidence:
            ent.drift_status = resolve_drift_status(ent.code_evidence, ent.doc_evidence)


def reconcile_architecture_drift(
    ontology: ArchitectureOntology,
    manifest: FactManifest,
    doc_ctx: DocReconciliationContext,
) -> ArchitectureDriftReport:
    """Reconcile doc_evidence vs. code_evidence, stitch cross-layer calls, and verify LLM claims."""
    _merge_matching_endpoints(ontology)
    stitched_count = _stitch_outbound_calls(ontology, manifest)
    _verify_llm_claims(ontology, set(manifest.verified_files))
    stale_doc_set = set(doc_ctx.stale_docs)

    focus_kinds = {
        OntologyEntityKind.SYSTEM,
        OntologyEntityKind.CONTAINER,
        OntologyEntityKind.DATA_ASSET,
        OntologyEntityKind.INTERFACE,
        OntologyEntityKind.CONTROL,
        OntologyEntityKind.METRIC,
    }
    counts = {
        DriftStatus.CONFIRMED: 0,
        DriftStatus.UNDOCUMENTED_REALITY: 0,
        DriftStatus.DOCUMENTATION_DRIFT: 0,
        DriftStatus.UNVERIFIED: 0,
    }
    summaries = {
        DriftStatus.CONFIRMED: "Confirmed by both code and documentation evidence.",
        DriftStatus.UNDOCUMENTED_REALITY: "Shadow architecture: found in code but missing from docs.",
        DriftStatus.DOCUMENTATION_DRIFT: "Documentation drift: claimed in docs but missing from code.",
    }
    findings: List[DriftFinding] = []
    for ent in ontology.entities:
        if ent.kind not in focus_kinds:
            continue
        counts[ent.drift_status] += 1
        if ent.drift_status == DriftStatus.UNVERIFIED:
            continue
        stale_refs = [d for d in ent.doc_evidence if d.split("#", 1)[0] in stale_doc_set]
        findings.append(
            DriftFinding(
                entity_id=ent.id,
                entity_name=ent.name,
                kind=ent.kind.value,
                status=ent.drift_status,
                summary=summaries[ent.drift_status],
                code_evidence=ent.code_evidence[:4],
                doc_evidence=ent.doc_evidence[:4],
                potentially_stale_docs=stale_refs,
            )
        )

    confirmed = counts[DriftStatus.CONFIRMED]
    shadow = counts[DriftStatus.UNDOCUMENTED_REALITY]
    stale = counts[DriftStatus.DOCUMENTATION_DRIFT]
    total_classified = confirmed + shadow + stale
    drift_score = round((shadow + stale) / total_classified, 3) if total_classified else 0.0
    rank = {
        DriftStatus.DOCUMENTATION_DRIFT: 0,
        DriftStatus.UNDOCUMENTED_REALITY: 1,
        DriftStatus.CONFIRMED: 2,
        DriftStatus.UNVERIFIED: 3,
    }
    findings.sort(key=lambda f: (rank[f.status], f.entity_name.lower()))

    report = ArchitectureDriftReport(
        confirmed_count=confirmed,
        undocumented_reality_count=shadow,
        documentation_drift_count=stale,
        unverified_count=counts[DriftStatus.UNVERIFIED],
        drift_score=drift_score,
        findings=findings[:80],
    )
    ontology.metadata["drift_report"] = report.model_dump()
    ontology.metadata["cross_layer_stitched_edges"] = stitched_count
    ontology.metadata["fact_manifest"] = {
        "dependency_count": len(manifest.dependencies),
        "commercial_sdks": manifest.commercial_sdks,
        "pattern_tag_count": len(manifest.pattern_tags),
        "outbound_http_count": len(manifest.outbound_endpoints),
        "infra_services": manifest.infra_services,
        "hard_contract_entities": doc_ctx.hard_contract_entities,
        "adr_count": len(doc_ctx.adrs),
        "stale_docs": doc_ctx.stale_docs,
        "boilerplate_skipped": doc_ctx.boilerplate_skipped,
    }
    return report
