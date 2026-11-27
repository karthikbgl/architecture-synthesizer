"""Deterministic extractor for architecture docs, Confluence wikis, diagrams, and chat transcripts."""

from __future__ import annotations

import re
from typing import Tuple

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

RELATION_PATTERNS: Tuple[Tuple[re.Pattern[str], RelationPredicate], ...] = (
    (
        re.compile(
            r"\b([A-Z][A-Za-z0-9 _-]{2,32}?)\s+(?:calls|uses|invokes|queries)\s+([A-Z][A-Za-z0-9 _-]{2,32})\b"
        ),
        RelationPredicate.USES,
    ),
    (
        re.compile(
            r"\b([A-Z][A-Za-z0-9 _-]{2,32}?)\s+(?:stores|persists|writes)\s+"
            r"(?:in|to)\s+([A-Z][A-Za-z0-9 _-]{2,32})\b"
        ),
        RelationPredicate.PERSISTS_IN,
    ),
    (
        re.compile(r"([A-Za-z0-9 _-]{2,32}?)\s*-->\s*([A-Za-z0-9 _-]{2,32})"),
        RelationPredicate.USES,
    ),
)
GLOSSARY_RE = re.compile(
    r"^\s*(?:[-*]\s*)?\*\*([A-Za-z][A-Za-z0-9 _-]{2,40})\*\*\s*[:\-]\s*(.+)$", re.MULTILINE
)
ACTOR_KEYWORDS = ("user", "customer", "admin", "architect", "analyst", "operator", "developer")
DATA_KEYWORDS = (
    "database",
    "postgres",
    "mysql",
    "redis",
    "mongo",
    "warehouse",
    "snowflake",
    "s3",
    "bucket",
    "kafka",
    "queue",
)
CONTROL_KEYWORDS = ("oauth", "jwt", "rbac", "tls", "mtls", "encryption", "gdpr", "soc2", "hipaa", "waf")
HEADING_RE = re.compile(r"^#{2,3}\s+([A-Za-z][A-Za-z0-9 &/_()\-]{2,60})\s*$", re.MULTILINE)
IGNORED_HEADINGS = {
    "table of contents",
    "contents",
    "license",
    "contributing",
    "translations",
    "changelog",
    "references",
    "acknowledgments",
    "acknowledgements",
    "credits",
    "faq",
    "sponsors",
}
TECH_MENTION_MAP = {
    "postgresql": ("PostgreSQL", OntologyEntityKind.DATA_ASSET),
    "postgres": ("PostgreSQL", OntologyEntityKind.DATA_ASSET),
    "mysql": ("MySQL", OntologyEntityKind.DATA_ASSET),
    "redis": ("Redis Cache", OntologyEntityKind.DATA_ASSET),
    "mongodb": ("MongoDB", OntologyEntityKind.DATA_ASSET),
    "kafka": ("Apache Kafka", OntologyEntityKind.DATA_ASSET),
    "kubernetes": ("Kubernetes", OntologyEntityKind.CONTAINER),
    "docker": ("Docker Runtime", OntologyEntityKind.CONTAINER),
    "graphql": ("GraphQL API", OntologyEntityKind.INTERFACE),
    "grpc": ("gRPC Interface", OntologyEntityKind.INTERFACE),
}


def _infer_kind(name: str) -> OntologyEntityKind:
    lowered = name.lower()
    if any(k in lowered for k in ACTOR_KEYWORDS):
        return OntologyEntityKind.ACTOR
    if any(k in lowered for k in DATA_KEYWORDS):
        return OntologyEntityKind.DATA_ASSET
    if any(k in lowered for k in CONTROL_KEYWORDS):
        return OntologyEntityKind.CONTROL
    if "api" in lowered or "gateway" in lowered or "endpoint" in lowered:
        return OntologyEntityKind.INTERFACE
    return OntologyEntityKind.CONTAINER


def analyze_text_artifact(
    artifact: IngestedArtifact,
    ontology: ArchitectureOntology,
    root_system_id: str,
) -> None:
    """Extract entities, relationships, security controls, and glossary terms from prose/diagrams."""
    content = artifact.content
    title = artifact.title

    # Extract explicit bold glossary definitions (**Term**: Definition)
    for term_name, definition in GLOSSARY_RE.findall(content):
        ontology.upsert_term(
            BusinessTerm(
                id=slugify_id("term", term_name),
                term=term_name.strip(),
                definition=definition.strip(),
                source=title,
            )
        )

    # Extract subject -> predicate -> object statements and Mermaid arrows
    for pattern, predicate in RELATION_PATTERNS:
        for raw_src, raw_dst in pattern.findall(content):
            src_name = raw_src.strip(" .,:;[]()")
            dst_name = raw_dst.strip(" .,:;[]()")
            if len(src_name) < 2 or len(dst_name) < 2 or src_name.lower() == dst_name.lower():
                continue
            src_kind = _infer_kind(src_name)
            dst_kind = _infer_kind(dst_name)
            src_id = slugify_id(src_kind.value[:4], src_name)
            dst_id = slugify_id(dst_kind.value[:4], dst_name)

            ontology.upsert_entity(
                OntologyEntity(
                    id=src_id,
                    name=src_name,
                    kind=src_kind,
                    parent_id=None if src_kind == OntologyEntityKind.ACTOR else root_system_id,
                    provenance=[title],
                    confidence=0.8,
                )
            )
            ontology.upsert_entity(
                OntologyEntity(
                    id=dst_id,
                    name=dst_name,
                    kind=dst_kind,
                    parent_id=None if dst_kind == OntologyEntityKind.ACTOR else root_system_id,
                    provenance=[title],
                    confidence=0.8,
                )
            )
            ontology.upsert_relation(
                OntologyRelation(
                    id=f"rel-{src_id}-{predicate.value}-{dst_id}",
                    source_id=src_id,
                    target_id=dst_id,
                    predicate=predicate,
                    description=f"Discovered from {title}",
                    provenance=[title],
                )
            )

    # Detect security/governance controls mentioned in requirements or docs
    lowered_content = content.lower()
    for control_kw in CONTROL_KEYWORDS:
        if re.search(rf"\b{re.escape(control_kw)}\b", lowered_content):
            ctrl_id = slugify_id("ctrl", control_kw)
            ontology.upsert_entity(
                OntologyEntity(
                    id=ctrl_id,
                    name=control_kw.upper(),
                    kind=OntologyEntityKind.CONTROL,
                    description=f"Security/governance control ({control_kw.upper()}) referenced in {title}",
                    parent_id=root_system_id,
                    provenance=[title],
                    tags=["security", "control"],
                )
            )
            ontology.upsert_relation(
                OntologyRelation(
                    id=f"rel-{root_system_id}-gov-{ctrl_id}",
                    source_id=root_system_id,
                    target_id=ctrl_id,
                    predicate=RelationPredicate.GOVERNED_BY,
                    provenance=[title],
                )
            )

    # Extract structured documentation sections (## / ### headings) and referenced technologies
    if artifact.artifact_type in {"document", "wiki"}:
        _extract_doc_sections_and_tech(artifact, ontology, root_system_id)


def _extract_doc_sections_and_tech(
    artifact: IngestedArtifact,
    ontology: ArchitectureOntology,
    root_system_id: str,
) -> None:
    """Extract Markdown/wiki sections as components and detect referenced platform technologies."""
    content = artifact.content
    title = artifact.title
    added_headings = 0
    for raw_heading in HEADING_RE.findall(content):
        heading = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", raw_heading).strip(" :-*")
        if len(heading) < 3 or heading.lower() in IGNORED_HEADINGS:
            continue
        sec_kind = _infer_kind(heading)
        if sec_kind == OntologyEntityKind.CONTAINER:
            sec_kind = OntologyEntityKind.COMPONENT
        sec_id = slugify_id(sec_kind.value[:4], heading)
        ontology.upsert_entity(
            OntologyEntity(
                id=sec_id,
                name=heading,
                kind=sec_kind,
                description=f"Documented capability/module read from section '{heading}' in {title}.",
                technology="Documentation Module",
                parent_id=root_system_id,
                provenance=[title],
                tags=["doc-section", artifact.plugin_name],
                confidence=0.78,
            )
        )
        ontology.upsert_relation(
            OntologyRelation(
                id=f"rel-{sec_id}-partof-{root_system_id}",
                source_id=sec_id,
                target_id=root_system_id,
                predicate=RelationPredicate.PART_OF,
                description=f"Documented in {title}",
                provenance=[title],
            )
        )
        added_headings += 1
        if added_headings >= 12:
            break

    lowered_content = content.lower()
    for keyword, (tech_name, tech_kind) in TECH_MENTION_MAP.items():
        if re.search(rf"\b{re.escape(keyword)}\b", lowered_content):
            tech_id = slugify_id(tech_kind.value[:4], tech_name)
            ontology.upsert_entity(
                OntologyEntity(
                    id=tech_id,
                    name=tech_name,
                    kind=tech_kind,
                    technology=tech_name,
                    description=f"{tech_name} referenced in documentation {title}.",
                    parent_id=root_system_id,
                    provenance=[title],
                    tags=["doc-referenced-tech"],
                    confidence=0.75,
                )
            )
            ontology.upsert_relation(
                OntologyRelation(
                    id=f"rel-{root_system_id}-uses-{tech_id}",
                    source_id=root_system_id,
                    target_id=tech_id,
                    predicate=RelationPredicate.USES,
                    description=f"Referenced in {title}",
                    provenance=[title],
                )
            )
