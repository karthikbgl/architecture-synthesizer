"""Canonical Semantic Architecture Ontology (Discover -> Ground -> Validate -> Expose -> Learn)."""

from __future__ import annotations

import re
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple

from pydantic import BaseModel, Field


class OntologyEntityKind(str, Enum):
    """Semantic entity classes in the ArchSynth Architecture Ontology."""

    DOMAIN = "domain"
    ACTOR = "actor"
    SYSTEM = "system"
    CONTAINER = "container"
    COMPONENT = "component"
    DATA_ASSET = "data_asset"
    INTERFACE = "interface"
    CONTROL = "control"
    METRIC = "metric"


class RelationPredicate(str, Enum):
    """Standardized semantic relationship predicates."""

    USES = "uses"
    EXPOSES = "exposes"
    PERSISTS_IN = "persists_in"
    DEPENDS_ON = "depends_on"
    PART_OF = "part_of"
    GOVERNED_BY = "governed_by"
    MAPS_TO_TERM = "maps_to_term"
    READS_FROM = "reads_from"
    WRITES_TO = "writes_to"
    INTERACTS_WITH = "interacts_with"


def slugify_id(prefix: str, name: str) -> str:
    """Create a deterministic, schema-safe unique identifier."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return f"{prefix}-{slug or 'unnamed'}"


class DriftStatus(str, Enum):
    """Bidirectional documentation-vs-code reconciliation state."""

    CONFIRMED = "confirmed"
    UNDOCUMENTED_REALITY = "undocumented_reality"
    DOCUMENTATION_DRIFT = "documentation_drift"
    UNVERIFIED = "unverified"


def resolve_drift_status(code_evidence: List[str], doc_evidence: List[str]) -> DriftStatus:
    """Compute deterministic drift classification from code and documentation evidence."""
    has_code = bool(code_evidence)
    has_doc = bool(doc_evidence)
    if has_code and has_doc:
        return DriftStatus.CONFIRMED
    if has_code:
        return DriftStatus.UNDOCUMENTED_REALITY
    if has_doc:
        return DriftStatus.DOCUMENTATION_DRIFT
    return DriftStatus.UNVERIFIED


class DriftFinding(BaseModel):
    """Single architecture reconciliation finding (confirmed, shadow reality, or stale doc)."""

    entity_id: str
    entity_name: str
    kind: str
    status: DriftStatus
    summary: str
    code_evidence: List[str] = Field(default_factory=list)
    doc_evidence: List[str] = Field(default_factory=list)
    potentially_stale_docs: List[str] = Field(default_factory=list)


class ArchitectureDriftReport(BaseModel):
    """Deterministic Stage-4 diff between documented architecture intent and parsed code reality."""

    confirmed_count: int = 0
    undocumented_reality_count: int = 0
    documentation_drift_count: int = 0
    unverified_count: int = 0
    drift_score: float = 0.0
    findings: List[DriftFinding] = Field(default_factory=list)


class BusinessTerm(BaseModel):
    """Certified enterprise glossary term."""

    id: str
    term: str
    definition: str
    synonyms: List[str] = Field(default_factory=list)
    linked_entity_ids: List[str] = Field(default_factory=list)
    certified: bool = False
    source: str = "discovered"


class OntologyEntity(BaseModel):
    """Node in the semantic architecture ontology."""

    id: str
    name: str
    kind: OntologyEntityKind
    description: str = ""
    technology: str = ""
    parent_id: Optional[str] = None
    tags: List[str] = Field(default_factory=list)
    attributes: Dict[str, Any] = Field(default_factory=dict)
    provenance: List[str] = Field(default_factory=list)
    code_evidence: List[str] = Field(default_factory=list)
    doc_evidence: List[str] = Field(default_factory=list)
    drift_status: DriftStatus = DriftStatus.UNVERIFIED
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    certified: bool = False


class OntologyRelation(BaseModel):
    """Directed semantic triple (subject -> predicate -> object) with provenance."""

    id: str
    source_id: str
    target_id: str
    predicate: RelationPredicate = RelationPredicate.USES
    description: str = ""
    protocol: str = ""
    provenance: List[str] = Field(default_factory=list)
    code_evidence: List[str] = Field(default_factory=list)
    doc_evidence: List[str] = Field(default_factory=list)
    drift_status: DriftStatus = DriftStatus.UNVERIFIED
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    certified: bool = False


class OntologyValidationReport(BaseModel):
    """Structural and semantic validation findings for an ontology."""

    is_valid: bool
    entity_count: int
    relation_count: int
    term_count: int
    certified_ratio: float
    errors: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


class OntologyQueryResult(BaseModel):
    """Ranked semantic lookup result from querying the architecture ontology."""

    query: str
    answerable: bool
    matched_entities: List[OntologyEntity] = Field(default_factory=list)
    matched_terms: List[BusinessTerm] = Field(default_factory=list)
    matched_relations: List[OntologyRelation] = Field(default_factory=list)
    summary: str = ""


class ArchitectureOntology(BaseModel):
    """Canonical project-scoped semantic architecture ontology."""

    project_id: str
    project_name: str
    description: str = ""
    version: int = 1
    engine: str = "native_graph"
    entities: List[OntologyEntity] = Field(default_factory=list)
    relations: List[OntologyRelation] = Field(default_factory=list)
    business_terms: List[BusinessTerm] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)

    def entity_map(self) -> Dict[str, OntologyEntity]:
        """Return entities indexed by unique ID."""
        return {entity.id: entity for entity in self.entities}

    def upsert_entity(self, candidate: OntologyEntity) -> OntologyEntity:
        """Merge or insert an entity while preserving certification and provenance."""
        existing = self.entity_map().get(candidate.id)
        if existing is None:
            if candidate.drift_status == DriftStatus.UNVERIFIED and (
                candidate.code_evidence or candidate.doc_evidence
            ):
                candidate.drift_status = resolve_drift_status(candidate.code_evidence, candidate.doc_evidence)
            self.entities.append(candidate)
            return candidate
        if not existing.description and candidate.description:
            existing.description = candidate.description
        if not existing.technology and candidate.technology:
            existing.technology = candidate.technology
        if not existing.parent_id and candidate.parent_id:
            existing.parent_id = candidate.parent_id
        existing.tags = sorted(set(existing.tags) | set(candidate.tags))
        existing.provenance = sorted(set(existing.provenance) | set(candidate.provenance))
        existing.code_evidence = sorted(set(existing.code_evidence) | set(candidate.code_evidence))
        existing.doc_evidence = sorted(set(existing.doc_evidence) | set(candidate.doc_evidence))
        if existing.code_evidence or existing.doc_evidence:
            existing.drift_status = resolve_drift_status(existing.code_evidence, existing.doc_evidence)
        existing.attributes.update(candidate.attributes)
        existing.confidence = max(existing.confidence, candidate.confidence)
        existing.certified = existing.certified or candidate.certified
        return existing

    def upsert_relation(self, candidate: OntologyRelation) -> OntologyRelation:
        """Merge or insert a relation deduplicated by (source, predicate, target)."""
        for existing in self.relations:
            if (
                existing.source_id == candidate.source_id
                and existing.target_id == candidate.target_id
                and existing.predicate == candidate.predicate
            ):
                if not existing.description and candidate.description:
                    existing.description = candidate.description
                if not existing.protocol and candidate.protocol:
                    existing.protocol = candidate.protocol
                existing.provenance = sorted(set(existing.provenance) | set(candidate.provenance))
                existing.code_evidence = sorted(set(existing.code_evidence) | set(candidate.code_evidence))
                existing.doc_evidence = sorted(set(existing.doc_evidence) | set(candidate.doc_evidence))
                if existing.code_evidence or existing.doc_evidence:
                    existing.drift_status = resolve_drift_status(
                        existing.code_evidence, existing.doc_evidence
                    )
                existing.confidence = max(existing.confidence, candidate.confidence)
                existing.certified = existing.certified or candidate.certified
                return existing
        if candidate.drift_status == DriftStatus.UNVERIFIED and (
            candidate.code_evidence or candidate.doc_evidence
        ):
            candidate.drift_status = resolve_drift_status(candidate.code_evidence, candidate.doc_evidence)
        self.relations.append(candidate)
        return candidate

    def upsert_term(self, candidate: BusinessTerm) -> BusinessTerm:
        """Merge or insert a business term by normalized term name or ID."""
        key = candidate.term.strip().lower()
        for existing in self.business_terms:
            if existing.id == candidate.id or existing.term.strip().lower() == key:
                if not existing.definition and candidate.definition:
                    existing.definition = candidate.definition
                existing.synonyms = sorted(set(existing.synonyms) | set(candidate.synonyms))
                existing.linked_entity_ids = sorted(
                    set(existing.linked_entity_ids) | set(candidate.linked_entity_ids)
                )
                existing.certified = existing.certified or candidate.certified
                return existing
        self.business_terms.append(candidate)
        return candidate

    def certify_entity(self, entity_id: str, certified: bool = True) -> bool:
        """Mark an entity as architect-certified (Learn stage)."""
        entity = self.entity_map().get(entity_id)
        if entity is None:
            return False
        entity.certified = certified
        if certified:
            entity.confidence = 1.0
        return True

    def validate_graph(self) -> OntologyValidationReport:
        """Validate referential integrity, orphans, and certification coverage."""
        entity_ids = set(self.entity_map().keys())
        errors: List[str] = []
        warnings: List[str] = []

        if not self.entities:
            warnings.append("Ontology contains no entities yet")

        connected_ids: Set[str] = set()
        for rel in self.relations:
            if rel.source_id not in entity_ids:
                errors.append(f"Relation {rel.id} references unknown source_id {rel.source_id!r}")
            if rel.target_id not in entity_ids:
                errors.append(f"Relation {rel.id} references unknown target_id {rel.target_id!r}")
            connected_ids.add(rel.source_id)
            connected_ids.add(rel.target_id)

        for entity in self.entities:
            if entity.parent_id and entity.parent_id not in entity_ids:
                errors.append(f"Entity {entity.id} references unknown parent_id {entity.parent_id!r}")
            if entity.parent_id:
                connected_ids.add(entity.id)
                connected_ids.add(entity.parent_id)

        if len(self.entities) > 1:
            orphans = sorted(entity_ids - connected_ids)
            if orphans:
                warnings.append(f"Unconnected orphan entities: {', '.join(orphans[:5])}")

        total_items = len(self.entities) + len(self.business_terms)
        certified_items = sum(1 for e in self.entities if e.certified) + sum(
            1 for t in self.business_terms if t.certified
        )
        ratio = round(certified_items / total_items, 4) if total_items else 0.0

        return OntologyValidationReport(
            is_valid=len(errors) == 0,
            entity_count=len(self.entities),
            relation_count=len(self.relations),
            term_count=len(self.business_terms),
            certified_ratio=ratio,
            errors=errors,
            warnings=warnings,
        )

    def query(self, query_text: str, top_k: int = 5) -> OntologyQueryResult:
        """Lexical + semantic tag search across entities, business terms, and relations."""
        tokens = [tok for tok in re.findall(r"[a-z0-9]+", query_text.lower()) if len(tok) > 1]
        if not tokens:
            return OntologyQueryResult(query=query_text, answerable=False, summary="Empty query")

        scored_entities: List[Tuple[float, OntologyEntity]] = []
        for entity in self.entities:
            haystack = " ".join(
                [entity.name, entity.description, entity.technology, entity.kind.value, *entity.tags]
            ).lower()
            hits = sum(1 for tok in tokens if tok in haystack)
            if hits > 0:
                boost = 0.25 if entity.certified else 0.0
                scored_entities.append((hits / len(tokens) + boost, entity))
        scored_entities.sort(key=lambda item: (-item[0], item[1].id))
        top_entities = [e for _, e in scored_entities[:top_k]]
        top_ids = {e.id for e in top_entities}

        scored_terms: List[Tuple[float, BusinessTerm]] = []
        for term in self.business_terms:
            haystack = " ".join([term.term, term.definition, *term.synonyms]).lower()
            hits = sum(1 for tok in tokens if tok in haystack)
            if hits > 0 or (set(term.linked_entity_ids) & top_ids):
                scored_terms.append((hits / max(len(tokens), 1), term))
        scored_terms.sort(key=lambda item: (-item[0], item[1].id))
        top_terms = [t for _, t in scored_terms[:top_k]]

        matched_rels = [
            rel for rel in self.relations if rel.source_id in top_ids or rel.target_id in top_ids
        ][: top_k * 2]

        answerable = bool(top_entities or top_terms)
        summary = (
            f"Matched {len(top_entities)} entities, {len(top_terms)} business terms, "
            f"and {len(matched_rels)} relations."
            if answerable
            else "No matching ontology concepts found for query."
        )
        return OntologyQueryResult(
            query=query_text,
            answerable=answerable,
            matched_entities=top_entities,
            matched_terms=top_terms,
            matched_relations=matched_rels,
            summary=summary,
        )
