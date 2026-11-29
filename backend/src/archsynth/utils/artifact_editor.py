"""Conversational artifact editor applying guarded natural-language mutations to architecture runs."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

from archsynth.domain.models import DiagramStyleConfig
from archsynth.domain.ontology import (
    ArchitectureOntology,
    OntologyEntity,
    OntologyEntityKind,
    OntologyRelation,
    RelationPredicate,
    slugify_id,
)

KIND_ALIASES: Dict[str, OntologyEntityKind] = {
    "actor": OntologyEntityKind.ACTOR,
    "user": OntologyEntityKind.ACTOR,
    "customer": OntologyEntityKind.ACTOR,
    "system": OntologyEntityKind.SYSTEM,
    "service": OntologyEntityKind.CONTAINER,
    "container": OntologyEntityKind.CONTAINER,
    "component": OntologyEntityKind.COMPONENT,
    "database": OntologyEntityKind.DATA_ASSET,
    "db": OntologyEntityKind.DATA_ASSET,
    "ledger": OntologyEntityKind.DATA_ASSET,
    "queue": OntologyEntityKind.DATA_ASSET,
    "api": OntologyEntityKind.INTERFACE,
    "gateway": OntologyEntityKind.INTERFACE,
    "interface": OntologyEntityKind.INTERFACE,
    "control": OntologyEntityKind.CONTROL,
}

FRAMEWORK_KEYWORDS: Dict[str, str] = {
    "c4": "c4",
    "togaf": "togaf",
    "bian": "bian",
    "finos calm": "finos_calm",
    "finos_calm": "finos_calm",
    "archimate": "archimate",
    "fsi": "fsi_payments",
    "payments": "fsi_payments",
}

KIND_WORD_PATTERN = "actor|system|service|container|component|database|api|gateway|interface|control"
RENAME_RE = re.compile(
    r"\brename\s+['\"]?([A-Za-z0-9 _.-]{2,48}?)['\"]?\s+to\s+"
    r"['\"]?([A-Za-z0-9 _.-]{2,48}?)['\"]?(?:[.!]|$)",
    flags=re.IGNORECASE,
)
REMOVE_RE = re.compile(
    r"\b(?:remove|delete)\s+(?:the\s+)?['\"]?([A-Za-z0-9 _.-]{2,48}?)['\"]?(?:[.!]|$)",
    flags=re.IGNORECASE,
)
CONNECT_RE = re.compile(
    r"\bconnect\s+['\"]?([A-Za-z0-9 _.-]{2,40}?)['\"]?\s+to\s+"
    r"['\"]?([A-Za-z0-9 _.-]{2,40}?)['\"]?(?:[.!]|$)",
    flags=re.IGNORECASE,
)
ADD_RE = re.compile(
    rf"\badd\s+(?:a\s+|an\s+|new\s+)?(?:({KIND_WORD_PATTERN})\s+)?"
    rf"['\"]?([A-Za-z0-9 _.-]{{2,48}}?)['\"]?(?:\s+as\s+({KIND_WORD_PATTERN}))?(?:[.!,]|$)",
    flags=re.IGNORECASE,
)


def _infer_entity_kind(name: str, explicit: Optional[str] = None) -> OntologyEntityKind:
    if explicit:
        mapped = KIND_ALIASES.get(explicit.strip().lower())
        if mapped:
            return mapped
    lowered = name.lower()
    for kw, kind in KIND_ALIASES.items():
        if re.search(rf"\b{re.escape(kw)}\b", lowered):
            return kind
    return OntologyEntityKind.CONTAINER


def _apply_framework_switch(text: str, cfg: DiagramStyleConfig, changes: List[str]) -> None:
    lowered = text.lower()
    if not any(word in lowered for word in ("diagram", "framework", "notation", "view", "switch")):
        return
    for key, fw_id in FRAMEWORK_KEYWORDS.items():
        if re.search(rf"\b{re.escape(key)}\b", lowered):
            cfg.framework = fw_id
            changes.append(f"Switched visual diagram structure to `{fw_id}`.")
            return


def _apply_rename(text: str, ontology: ArchitectureOntology, changes: List[str]) -> None:
    match = RENAME_RE.search(text)
    if not match:
        return
    old_name, new_name = match.group(1).strip(), match.group(2).strip()
    for ent in ontology.entities:
        if ent.name.lower() == old_name.lower():
            ent.name = new_name
            changes.append(f"Renamed `{old_name}` to `{new_name}`.")
            return


def _apply_remove(text: str, ontology: ArchitectureOntology, changes: List[str]) -> None:
    match = REMOVE_RE.search(text)
    if not match:
        return
    raw_name = match.group(1).strip()
    target_lower = raw_name.lower()
    removed_ids = {e.id for e in ontology.entities if e.name.lower() == target_lower}
    if not removed_ids:
        return
    ontology.entities = [e for e in ontology.entities if e.id not in removed_ids]
    ontology.relations = [
        r for r in ontology.relations if r.source_id not in removed_ids and r.target_id not in removed_ids
    ]
    changes.append(f"Removed entity `{raw_name}` and its edges.")


def _apply_connect(text: str, ontology: ArchitectureOntology, root_id: str, changes: List[str]) -> bool:
    match = CONNECT_RE.search(text)
    if not match:
        return False
    src_ent = _find_or_create(ontology, match.group(1).strip(), root_id)
    dst_ent = _find_or_create(ontology, match.group(2).strip(), root_id)
    ontology.upsert_relation(
        OntologyRelation(
            id=f"rel-{src_ent.id}-uses-{dst_ent.id}",
            source_id=src_ent.id,
            target_id=dst_ent.id,
            predicate=RelationPredicate.USES,
            description=f"Added via conversational edit: {text[:80]}",
            provenance=["chat-edit"],
        )
    )
    changes.append(f"Connected `{src_ent.name}` → `{dst_ent.name}`.")
    return True


def _apply_add(text: str, ontology: ArchitectureOntology, root_id: str, changes: List[str]) -> None:
    match = ADD_RE.search(text)
    if not match:
        return
    explicit_kind = match.group(1) or match.group(3)
    ent_name = match.group(2).strip()
    if ent_name.lower() in {"a", "an", "the", "section", "note"}:
        return
    kind = _infer_entity_kind(ent_name, explicit_kind)
    ent_id = slugify_id(kind.value[:4], ent_name)
    ontology.upsert_entity(
        OntologyEntity(
            id=ent_id,
            name=ent_name,
            kind=kind,
            description=f"Added via conversational artifact edit: {text[:120]}",
            parent_id=None if kind == OntologyEntityKind.ACTOR else root_id,
            provenance=["chat-edit"],
            certified=True,
            confidence=1.0,
        )
    )
    if ent_id != root_id:
        pred = (
            RelationPredicate.GOVERNED_BY if kind == OntologyEntityKind.CONTROL else RelationPredicate.PART_OF
        )
        src_id, dst_id = (root_id, ent_id) if kind == OntologyEntityKind.CONTROL else (ent_id, root_id)
        ontology.upsert_relation(
            OntologyRelation(
                id=f"rel-{src_id}-{pred.value}-{dst_id}",
                source_id=src_id,
                target_id=dst_id,
                predicate=pred,
                provenance=["chat-edit"],
            )
        )
    changes.append(f"Added `{ent_name}` ({kind.value}) to architecture.")


def apply_conversational_ontology_edit(
    ontology: ArchitectureOntology,
    diagram_config: DiagramStyleConfig,
    instruction: str,
) -> Tuple[ArchitectureOntology, DiagramStyleConfig, List[str]]:
    """Parse structured architecture edit intents from chat and apply them to ontology & diagram config."""
    updated_ont = ontology.model_copy(deep=True)
    updated_cfg = diagram_config.model_copy(deep=True)
    changes: List[str] = []
    text = instruction.strip()
    root_id = next(
        (e.id for e in updated_ont.entities if e.kind == OntologyEntityKind.SYSTEM),
        slugify_id("sys", updated_ont.project_name),
    )

    _apply_framework_switch(text, updated_cfg, changes)
    _apply_rename(text, updated_ont, changes)
    _apply_remove(text, updated_ont, changes)
    did_connect = _apply_connect(text, updated_ont, root_id, changes)
    if not did_connect:
        _apply_add(text, updated_ont, root_id, changes)

    if changes:
        updated_ont.version += 1
    return updated_ont, updated_cfg, changes


def _find_or_create(
    ontology: ArchitectureOntology,
    name: str,
    root_id: str,
) -> OntologyEntity:
    for ent in ontology.entities:
        if ent.name.lower() == name.lower():
            return ent
    kind = _infer_entity_kind(name)
    return ontology.upsert_entity(
        OntologyEntity(
            id=slugify_id(kind.value[:4], name),
            name=name,
            kind=kind,
            parent_id=None if kind == OntologyEntityKind.ACTOR else root_id,
            provenance=["chat-edit"],
            certified=True,
            confidence=1.0,
        )
    )


def build_storage_file_map(
    run_id: str,
    output_target: str,
    output_format: str,
    rendered_output: str,
    summary: Dict[str, Any],
) -> Dict[str, str]:
    """Assemble decoupled architecture files ready to store in Local/Confluence/SharePoint/S3."""
    ext = "md" if output_format == "markdown" else ("yaml" if output_format == "yaml" else "json")
    raw_artifacts = summary.get("artifacts")
    artifacts: Dict[str, Any] = raw_artifacts if isinstance(raw_artifacts, dict) else {}
    files: Dict[str, str] = {
        f"spec-{output_target}.{ext}": rendered_output,
        "manifest.json": json.dumps(
            {
                "run_id": run_id,
                "output_target": output_target,
                "output_format": output_format,
                "entity_count": summary.get("entity_count", 0),
                "read_profile": summary.get("read_profile", {}),
            },
            indent=2,
        ),
    }
    if isinstance(artifacts.get("markdown_blueprint"), str):
        files["blueprint.md"] = artifacts["markdown_blueprint"]
    if isinstance(artifacts.get("application_summary"), dict):
        files["application-summary.json"] = json.dumps(artifacts["application_summary"], indent=2)
    if isinstance(artifacts.get("mermaid_diagram"), str):
        files["diagram.mmd"] = artifacts["mermaid_diagram"]
    if isinstance(artifacts.get("graph_nodes"), list):
        files["graph.json"] = json.dumps(
            {
                "diagram_config": artifacts.get("diagram_config", {}),
                "nodes": artifacts.get("graph_nodes", []),
                "edges": artifacts.get("graph_edges", []),
            },
            indent=2,
        )
    return files
