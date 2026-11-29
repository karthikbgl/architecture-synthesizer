"""Skill pack selection (Stage 0), prompt injection (Map/Reduce), and strict ontology grounding."""

from __future__ import annotations

import json
import posixpath
import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from archsynth.domain.ontology import (
    ArchitectureOntology,
    BusinessTerm,
    OntologyEntity,
    OntologyEntityKind,
    OntologyRelation,
    RelationPredicate,
    slugify_id,
)
from archsynth.domain.skills import SkillContext, SkillGrounding, SkillMatch, SkillSpec
from archsynth.plugins.base import SkillPlugin

MAX_ITEMS_PER_RULE = 12
LINE_SUFFIX_RE = re.compile(r":(\d+)(?:-\d+)?$")


def build_skill_context(
    paths: Iterable[str],
    imports: Iterable[str],
    technologies: Iterable[str],
    text_chunks: Iterable[str],
) -> SkillContext:
    """Assemble a SkillContext from boundary_extractor / extract_interfaces digests."""
    return SkillContext(
        paths=sorted({p for p in paths if p}),
        imports={i for i in imports if i},
        technologies={t for t in technologies if t},
        text="\n".join(c for c in text_chunks if c),
    )


def select_skills(
    skills: Sequence[SkillPlugin],
    ctx: SkillContext,
    phase: str,
    disabled: Optional[Iterable[str]] = None,
) -> List[Tuple[SkillPlugin, SkillMatch]]:
    """Stage 0: keep only enabled, phase-compatible skills whose deterministic triggers match."""
    blocked = set(disabled or [])
    selected: List[Tuple[SkillPlugin, SkillMatch]] = []
    for plugin in skills:
        if plugin.name in blocked or not plugin.applies_to_phase(phase):
            continue
        match = plugin.matches(ctx)
        if match.matched:
            selected.append((plugin, match))
    selected.sort(key=lambda pair: (-pair[0].spec.priority, pair[0].name))
    return selected


def skill_output_keys(selected: Sequence[Tuple[SkillPlugin, SkillMatch]]) -> List[str]:
    """Merged JSON output keys contributed by the active skills (stable order)."""
    keys: List[str] = []
    for plugin, _ in selected:
        for key in plugin.spec.output_schema:
            if key not in keys:
                keys.append(key)
    return keys


def render_skill_prompt(
    selected: Sequence[Tuple[SkillPlugin, SkillMatch]],
    max_chars: int = 6000,
) -> str:
    """Render active skill instructions + output schemas (progressive disclosure within a char budget)."""
    blocks: List[str] = []
    used = 0
    for plugin, match in selected:
        spec = plugin.spec
        block = (
            f"### Skill: {spec.name} (id: {spec.id})\n"
            f"Triggered by: {', '.join(match.evidence[:4])}\n\n"
            f"{spec.instructions}\n\n"
            f"Add these keys to your JSON response (schema):\n"
            f"{json.dumps(spec.output_schema, indent=2)}"
        )
        if used + len(block) > max_chars and blocks:
            break
        blocks.append(block)
        used += len(block)
    if not blocks:
        return ""
    return "## ACTIVE SKILLS\n\n" + "\n\n".join(blocks)


def skill_system_addendum(keys: Sequence[str]) -> str:
    """System-prompt addendum extending the strict JSON contract with skill keys."""
    if not keys:
        return ""
    return (
        " Also include these additional skill detection keys when evidence exists: " + ", ".join(keys) + "."
    )


@dataclass
class GroundingStats:
    """Aggregate result of grounding skill detections into ontology metadata."""

    grounded: int = 0
    rejected: int = 0
    labels: Set[str] = field(default_factory=set)

    def merge(self, other: GroundingStats) -> None:
        self.grounded += other.grounded
        self.rejected += other.rejected
        self.labels |= other.labels


def _normalize_label(prefix: str, value: str) -> str:
    return f"{prefix}:{' '.join(value.strip().lower().split())}"


def _iter_strings(value: Any) -> List[str]:
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, list):
        return [str(v) for v in value if isinstance(v, (str, int, float)) and str(v).strip()]
    return []


def _evidence_path(raw: str) -> str:
    return posixpath.normpath(LINE_SUFFIX_RE.sub("", raw.strip()).lstrip("./"))


def evidence_is_grounded(raw_evidence: Any, valid_paths: Set[str]) -> Optional[str]:
    """Return a verified `file[:line]` provenance string, or None if no cited file was actually read."""
    for candidate in _iter_strings(raw_evidence):
        path = _evidence_path(candidate)
        if path in valid_paths or any(vp.endswith(f"/{path}") for vp in valid_paths):
            return candidate.strip()
    return None


def _ground_attributes(
    rule: SkillGrounding,
    spec: SkillSpec,
    value: Any,
    owner: OntologyEntity,
    stats: GroundingStats,
) -> None:
    owner.attributes.setdefault("skills", {}).setdefault(spec.id, {})[rule.key] = value
    if rule.label_prefix:
        for text in _iter_strings(value):
            label = _normalize_label(rule.label_prefix, text)
            stats.labels.add(label)
            if label not in owner.tags:
                owner.tags.append(label)
    stats.grounded += 1


def _ground_terms(
    spec: SkillSpec, value: Any, owner_name: str, ontology: ArchitectureOntology, stats: GroundingStats
) -> None:
    for term in _iter_strings(value)[:MAX_ITEMS_PER_RULE]:
        ontology.upsert_term(
            BusinessTerm(
                id=slugify_id("term", term),
                term=term.strip(),
                definition=f"Ubiquitous term observed in {owner_name} (skill: {spec.id}).",
                source=f"skill:{spec.id}",
            )
        )
        stats.grounded += 1


def _kind_for(rule: SkillGrounding) -> OntologyEntityKind:
    try:
        return OntologyEntityKind(rule.kind)
    except ValueError:
        return OntologyEntityKind.COMPONENT


def _link_participants(
    ontology: ArchitectureOntology, entity: OntologyEntity, names: List[str], provenance: str
) -> None:
    by_name = {e.name.lower(): e.id for e in ontology.entities if e.kind == OntologyEntityKind.CONTAINER}
    for name in names:
        target = by_name.get(name.strip().lower())
        if target and target != entity.id:
            ontology.upsert_relation(
                OntologyRelation(
                    id=f"rel-{entity.id}-interacts-{target}",
                    source_id=entity.id,
                    target_id=target,
                    predicate=RelationPredicate.INTERACTS_WITH,
                    provenance=[provenance],
                )
            )


def _ground_entity_item(
    rule: SkillGrounding,
    spec: SkillSpec,
    item: Dict[str, Any],
    ontology: ArchitectureOntology,
    owner: OntologyEntity,
    valid_paths: Set[str],
    stats: GroundingStats,
) -> None:
    name = str(item.get(rule.name_field) or "").strip()
    evidence = (
        evidence_is_grounded(item.get(rule.evidence_field), valid_paths) if rule.evidence_field else "n/a"
    )
    if not name or evidence is None:
        stats.rejected += 1
        return
    label_value = str(item.get(rule.label_field or rule.name_field) or name)
    label = _normalize_label(rule.label_prefix or spec.category, label_value)
    detail = ", ".join(f"{k}={v}" for k, v in item.items() if k != rule.name_field and v)[:240]
    entity = ontology.upsert_entity(
        OntologyEntity(
            id=slugify_id(_kind_for(rule).value[:4], f"{owner.name}-{name}"),
            name=name,
            kind=_kind_for(rule),
            description=f"{label_value} ({spec.name}). {detail}".strip(),
            technology=str(item.get("external_dependency") or ""),
            parent_id=owner.id,
            tags=[label, f"skill:{spec.id}"],
            attributes={"skill_detection": item},
            provenance=[evidence] if evidence != "n/a" else [f"skill:{spec.id}"],
            confidence=0.86,
        )
    )
    ontology.upsert_relation(
        OntologyRelation(
            id=f"rel-{entity.id}-partof-{owner.id}",
            source_id=entity.id,
            target_id=owner.id,
            predicate=RelationPredicate.PART_OF,
            provenance=entity.provenance,
        )
    )
    if rule.participants_field:
        _link_participants(
            ontology, entity, _iter_strings(item.get(rule.participants_field)), entity.provenance[0]
        )
    stats.labels.add(label)
    stats.grounded += 1


def ground_detections(
    ontology: ArchitectureOntology,
    owner: OntologyEntity,
    detections: Dict[str, Any],
    specs: Sequence[SkillSpec],
    valid_paths: Set[str],
) -> GroundingStats:
    """Map skill detections into ontology tags/entities, rejecting claims without read-file evidence."""
    stats = GroundingStats()
    for spec in specs:
        for rule in spec.grounding:
            value = detections.get(rule.key)
            if value in (None, "", [], {}):
                continue
            if rule.mode == "service_attributes":
                _ground_attributes(rule, spec, value, owner, stats)
            elif rule.mode == "terms":
                _ground_terms(spec, value, owner.name, ontology, stats)
            elif isinstance(value, list):
                for item in value[:MAX_ITEMS_PER_RULE]:
                    if isinstance(item, dict):
                        _ground_entity_item(rule, spec, item, ontology, owner, valid_paths, stats)
                    else:
                        stats.rejected += 1
    return stats
