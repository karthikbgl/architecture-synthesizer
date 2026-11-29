"""Two-track documentation parser: Track A (Hard Contracts & Diagrams) vs. Track B (Prose & ADRs)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import yaml
from pydantic import BaseModel, Field

from archsynth.domain.models import IngestedArtifact
from archsynth.domain.ontology import (
    ArchitectureOntology,
    DriftStatus,
    OntologyEntity,
    OntologyEntityKind,
    OntologyRelation,
    RelationPredicate,
    slugify_id,
)

BOILERPLATE_DOC_NAMES = {
    "changelog.md",
    "changes.md",
    "history.md",
    "license",
    "license.md",
    "license.txt",
    "contributing.md",
    "code_of_conduct.md",
    "security.md",
    "authors.md",
    "notice",
}
STALE_THRESHOLD_SECONDS = 365 * 24 * 3600

MERMAID_BLOCK_RE = re.compile(r"```(?:mermaid|plantuml)\s*\n(.*?)```", flags=re.DOTALL | re.IGNORECASE)
ARROW_EDGE_RE = re.compile(
    r"^\s*([A-Za-z0-9_.\-]+)(?:\[[^\]]*\]|\([^)]*\))?\s*(?:-->|->|==>|\.\.>)\s*"
    r"(?:\|([^|]+)\|\s*)?([A-Za-z0-9_.\-]+)(?:\[[^\]]*\]|\([^)]*\))?",
    flags=re.MULTILINE,
)
PROTO_RPC_RE = re.compile(r"\brpc\s+([A-Za-z0-9_]+)\s*\(\s*([^)]+)\s*\)\s*returns\s*\(\s*([^)]+)\s*\)")
GRAPHQL_OP_RE = re.compile(
    r"(?:^|\{)\s*([a-zA-Z0-9_]+)\s*(?:\([^)]*\))?\s*:\s*([A-Za-z0-9_\[\]!]+)",
    re.MULTILINE,
)
HEADING_RE = re.compile(r"^(#{1,3})\s+(.+?)\s*$", flags=re.MULTILINE)
DOC_TECH_KEYWORDS: Dict[str, Tuple[str, OntologyEntityKind]] = {
    "redis": ("Redis", OntologyEntityKind.DATA_ASSET),
    "kafka": ("Kafka", OntologyEntityKind.DATA_ASSET),
    "rabbitmq": ("RabbitMQ", OntologyEntityKind.DATA_ASSET),
    "postgres": ("PostgreSQL", OntologyEntityKind.DATA_ASSET),
    "postgresql": ("PostgreSQL", OntologyEntityKind.DATA_ASSET),
    "mongodb": ("MongoDB", OntologyEntityKind.DATA_ASSET),
    "elasticsearch": ("Elasticsearch", OntologyEntityKind.DATA_ASSET),
    "snowflake": ("Snowflake", OntologyEntityKind.DATA_ASSET),
    "stripe": ("Stripe", OntologyEntityKind.SYSTEM),
    "twilio": ("Twilio", OntologyEntityKind.SYSTEM),
    "auth0": ("Auth0", OntologyEntityKind.CONTROL),
    "okta": ("Okta", OntologyEntityKind.CONTROL),
    "datadog": ("Datadog", OntologyEntityKind.METRIC),
}


class DocSectionChunk(BaseModel):
    """Single Markdown heading chunk with ADR & freshness metadata."""

    source_path: str
    heading: str
    anchor: str
    content: str
    is_adr: bool = False
    potentially_stale: bool = False


class AdrSummary(BaseModel):
    """Structured Architecture Decision Record extracted from docs/adr/*.md."""

    source_path: str
    title: str
    decision: str
    context: str = ""
    consequences: str = ""
    potentially_stale: bool = False


class DocReconciliationContext(BaseModel):
    """Output of Track A (Hard Contracts) and Track B (Prose/ADR) parsing."""

    hard_contract_entities: int = 0
    embedded_diagram_edges: int = 0
    boilerplate_skipped: List[str] = Field(default_factory=list)
    stale_docs: List[str] = Field(default_factory=list)
    adrs: List[AdrSummary] = Field(default_factory=list)
    chunks: List[DocSectionChunk] = Field(default_factory=list)
    prior_prompt_context: str = ""


def is_boilerplate_doc(title: str) -> bool:
    """Return True if a doc file is boilerplate (CHANGELOG, LICENSE, CONTRIBUTING, etc.)."""
    base = Path(title.replace("\\", "/")).name.lower()
    if base in BOILERPLATE_DOC_NAMES:
        return True
    lower = title.lower()
    return "generated-api-docs" in lower or "typedoc/" in lower


def _is_adr_path(title: str, content: str) -> bool:
    lower = title.replace("\\", "/").lower()
    if "/adr/" in lower or lower.startswith("adr/") or Path(lower).name.startswith("adr-"):
        return True
    first_line = content.lstrip().splitlines()[0].lower() if content.strip() else ""
    return first_line.startswith("# adr")


def _anchor_slug(heading: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", heading.strip().lower()).strip("-") or "section"


def chunk_markdown_by_headings(
    source_path: str,
    content: str,
    *,
    is_adr: bool = False,
    potentially_stale: bool = False,
) -> List[DocSectionChunk]:
    """Chunk Markdown by # / ## / ### headings so architectural sections remain intact."""
    matches = list(HEADING_RE.finditer(content))
    if not matches:
        text = content.strip()[:1600]
        if not text:
            return []
        return [
            DocSectionChunk(
                source_path=source_path,
                heading=Path(source_path).name,
                anchor="top",
                content=text,
                is_adr=is_adr,
                potentially_stale=potentially_stale,
            )
        ]

    chunks: List[DocSectionChunk] = []
    for idx, match in enumerate(matches[:20]):
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(content)
        heading = match.group(2).strip()
        body = content[start:end].strip()[:1400]
        if not body:
            continue
        chunks.append(
            DocSectionChunk(
                source_path=source_path,
                heading=heading,
                anchor=_anchor_slug(heading),
                content=body,
                is_adr=is_adr,
                potentially_stale=potentially_stale,
            )
        )
    return chunks


def extract_adr_summary(
    source_path: str,
    content: str,
    *,
    potentially_stale: bool = False,
) -> AdrSummary:
    """Extract Title, Context, Decision, and Consequences from an ADR Markdown document."""
    chunks = chunk_markdown_by_headings(
        source_path, content, is_adr=True, potentially_stale=potentially_stale
    )
    title = Path(source_path).stem
    for line in content.splitlines():
        if line.strip().startswith("# "):
            title = line.strip().lstrip("# ").strip()
            break
    context = ""
    decision = ""
    consequences = ""
    for ch in chunks:
        h = ch.heading.lower()
        if "context" in h and not context:
            context = ch.content[:400]
        elif "decision" in h and not decision:
            decision = ch.content[:500]
        elif "consequence" in h and not consequences:
            consequences = ch.content[:400]
    if not decision:
        decision = content.strip()[:400]
    return AdrSummary(
        source_path=source_path,
        title=title,
        decision=decision,
        context=context,
        consequences=consequences,
        potentially_stale=potentially_stale,
    )


def _parse_structured_spec(title: str, content: str) -> Optional[Dict[str, Any]]:
    try:
        parsed = json.loads(content) if title.lower().endswith(".json") else yaml.safe_load(content)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def _ingest_openapi_or_asyncapi(
    title: str,
    content: str,
    ontology: ArchitectureOntology,
    root_system_id: str,
) -> int:
    spec = _parse_structured_spec(title, content)
    if not spec:
        return 0
    added = 0
    if "openapi" in spec or "swagger" in spec:
        paths = spec.get("paths") or {}
        if isinstance(paths, dict):
            for route, methods in list(paths.items())[:60]:
                if not isinstance(methods, dict):
                    continue
                for method, op in methods.items():
                    m_up = str(method).upper()
                    if m_up not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
                        continue
                    summary = ""
                    if isinstance(op, dict):
                        summary = str(op.get("summary") or op.get("description") or "")
                    ent_id = slugify_id("iface", f"doc-{m_up}-{route}")
                    ev = f"{title}#/paths/{route}"
                    ontology.upsert_entity(
                        OntologyEntity(
                            id=ent_id,
                            name=f"{m_up} {route}",
                            kind=OntologyEntityKind.INTERFACE,
                            technology="OpenAPI",
                            description=summary or f"Documented OpenAPI endpoint {m_up} {route}",
                            parent_id=root_system_id,
                            provenance=[ev],
                            doc_evidence=[ev],
                            confidence=0.95,
                            attributes={"contract_type": "openapi", "path": route, "method": m_up},
                        )
                    )
                    added += 1
    if "asyncapi" in spec:
        channels = spec.get("channels") or {}
        if isinstance(channels, dict):
            for channel_name in list(channels.keys())[:40]:
                ent_id = slugify_id("iface", f"async-{channel_name}")
                ev = f"{title}#/channels/{channel_name}"
                ontology.upsert_entity(
                    OntologyEntity(
                        id=ent_id,
                        name=f"EVENT {channel_name}",
                        kind=OntologyEntityKind.INTERFACE,
                        technology="AsyncAPI",
                        description=f"Documented AsyncAPI event channel {channel_name}",
                        parent_id=root_system_id,
                        provenance=[ev],
                        doc_evidence=[ev],
                        confidence=0.94,
                        attributes={"contract_type": "asyncapi", "channel": channel_name},
                    )
                )
                added += 1
    return added


def _ingest_proto_or_graphql(
    title: str,
    content: str,
    ontology: ArchitectureOntology,
    root_system_id: str,
) -> int:
    lower = title.lower()
    added = 0
    if lower.endswith(".proto"):
        for rpc_name, req, resp in PROTO_RPC_RE.findall(content)[:40]:
            ent_id = slugify_id("iface", f"grpc-{rpc_name}")
            ev = f"{title}#rpc:{rpc_name}"
            ontology.upsert_entity(
                OntologyEntity(
                    id=ent_id,
                    name=f"gRPC {rpc_name}({req.strip()}) -> {resp.strip()}",
                    kind=OntologyEntityKind.INTERFACE,
                    technology="gRPC / Protobuf",
                    description=f"Protobuf RPC {rpc_name}",
                    parent_id=root_system_id,
                    provenance=[ev],
                    doc_evidence=[ev],
                    confidence=0.94,
                )
            )
            added += 1
    elif lower.endswith((".graphql", ".gql")):
        for field_name, return_type in GRAPHQL_OP_RE.findall(content)[:40]:
            if field_name.lower() in {"type", "input", "enum", "schema", "interface"}:
                continue
            ent_id = slugify_id("iface", f"gql-{field_name}")
            ev = f"{title}#graphql:{field_name}"
            ontology.upsert_entity(
                OntologyEntity(
                    id=ent_id,
                    name=f"GraphQL {field_name}: {return_type}",
                    kind=OntologyEntityKind.INTERFACE,
                    technology="GraphQL",
                    description=f"GraphQL schema operation {field_name}",
                    parent_id=root_system_id,
                    provenance=[ev],
                    doc_evidence=[ev],
                    confidence=0.92,
                )
            )
            added += 1
    return added


def _ingest_embedded_diagrams(
    title: str,
    content: str,
    ontology: ArchitectureOntology,
    root_system_id: str,
) -> int:
    edges_added = 0
    ev = f"{title}#diagram"
    for block in MERMAID_BLOCK_RE.findall(content):
        for src_raw, label_raw, dst_raw in ARROW_EDGE_RE.findall(block)[:40]:
            if src_raw.lower() in {"flowchart", "graph", "subgraph", "end"}:
                continue
            src_id = slugify_id("docnode", src_raw)
            dst_id = slugify_id("docnode", dst_raw)
            for nid, nname in ((src_id, src_raw), (dst_id, dst_raw)):
                ontology.upsert_entity(
                    OntologyEntity(
                        id=nid,
                        name=nname,
                        kind=OntologyEntityKind.COMPONENT,
                        technology="Documented Diagram Node",
                        parent_id=root_system_id,
                        provenance=[ev],
                        doc_evidence=[ev],
                        confidence=0.82,
                    )
                )
            ontology.upsert_relation(
                OntologyRelation(
                    id=f"rel-doc-{src_id}-{dst_id}",
                    source_id=src_id,
                    target_id=dst_id,
                    predicate=RelationPredicate.USES,
                    description=(label_raw or "").strip(),
                    provenance=[ev],
                    doc_evidence=[ev],
                    confidence=0.82,
                )
            )
            edges_added += 1
    return edges_added


def _attach_doc_technology_claims(
    title: str,
    content: str,
    ontology: ArchitectureOntology,
    root_system_id: str,
    potentially_stale: bool,
) -> None:
    """Link documented infrastructure/partner technologies so drift detection can compare with code."""
    lower = content.lower()
    ev = f"{title}#stale" if potentially_stale else title
    for kw, (display_name, kind) in DOC_TECH_KEYWORDS.items():
        if re.search(rf"\b{re.escape(kw)}\b", lower):
            ent_id = slugify_id("tech", display_name)
            existing = next(
                (e for e in ontology.entities if e.name.strip().lower() == display_name.lower()),
                None,
            )
            target_id = existing.id if existing else ent_id
            ontology.upsert_entity(
                OntologyEntity(
                    id=target_id,
                    name=existing.name if existing else display_name,
                    kind=existing.kind if existing else kind,
                    technology=display_name,
                    description=f"Documented technology/integration: {display_name}",
                    parent_id=existing.parent_id if existing else root_system_id,
                    provenance=[ev],
                    doc_evidence=[ev],
                    confidence=0.78 if potentially_stale else 0.88,
                    attributes={"potentially_stale_doc": potentially_stale},
                )
            )


def _backfill_code_evidence(ontology: ArchitectureOntology) -> None:
    code_exts = (".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".java", ".rs", ".sql")
    for ent in ontology.entities:
        if ent.code_evidence or ent.doc_evidence or not ent.provenance:
            continue
        code_refs = [p for p in ent.provenance if p.endswith(code_exts) or ":" in p]
        if code_refs:
            ent.code_evidence = sorted(set(code_refs))
            ent.drift_status = DriftStatus.UNDOCUMENTED_REALITY


def _build_prior_prompt_context(ctx: DocReconciliationContext) -> str:
    prior_lines: List[str] = []
    if ctx.adrs:
        prior_lines.append("## Architecture Decision Records (ADRs)")
        for adr in ctx.adrs[:8]:
            stale_tag = " [POTENTIALLY STALE]" if adr.potentially_stale else ""
            prior_lines.append(f"- **{adr.title}** (`{adr.source_path}`){stale_tag}: {adr.decision[:240]}")
    readme_chunks = [c for c in ctx.chunks if not c.is_adr and "readme" in c.source_path.lower()][:6]
    if readme_chunks:
        prior_lines.append("## Documented System Intent (README)")
        for ch in readme_chunks:
            stale_tag = " [POTENTIALLY STALE]" if ch.potentially_stale else ""
            prior_lines.append(
                f"- **{ch.heading}** (`{ch.source_path}#{ch.anchor}`){stale_tag}: {ch.content[:220]}"
            )
    return "\n".join(prior_lines)


def _process_doc_artifact(
    art: IngestedArtifact,
    latest_code_mtime: float,
    ctx: DocReconciliationContext,
    ontology: ArchitectureOntology,
    root_system_id: str,
) -> None:
    title = art.title.replace("\\", "/").lstrip("./")
    lower = title.lower()
    if is_boilerplate_doc(title):
        ctx.boilerplate_skipped.append(title)
        return
    if any(tok in lower for tok in ("openapi", "swagger", "asyncapi")) and lower.endswith(
        (".yaml", ".yml", ".json")
    ):
        ctx.hard_contract_entities += _ingest_openapi_or_asyncapi(
            title, art.content, ontology, root_system_id
        )
        return
    if lower.endswith((".proto", ".graphql", ".gql")):
        ctx.hard_contract_entities += _ingest_proto_or_graphql(title, art.content, ontology, root_system_id)
        return

    is_doc = art.artifact_type in {"document", "doc", "wiki", "markdown"} or lower.endswith(
        (".md", ".mdx", ".rst")
    )
    if not is_doc:
        return

    doc_mtime = art.metadata.get("mtime")
    potentially_stale = (
        isinstance(doc_mtime, (int, float))
        and latest_code_mtime > 0
        and (latest_code_mtime - float(doc_mtime)) > STALE_THRESHOLD_SECONDS
    )
    if potentially_stale:
        ctx.stale_docs.append(title)

    ctx.embedded_diagram_edges += _ingest_embedded_diagrams(title, art.content, ontology, root_system_id)
    is_adr = _is_adr_path(title, art.content)
    ctx.chunks.extend(
        chunk_markdown_by_headings(title, art.content, is_adr=is_adr, potentially_stale=potentially_stale)
    )
    if is_adr:
        ctx.adrs.append(extract_adr_summary(title, art.content, potentially_stale=potentially_stale))
    _attach_doc_technology_claims(title, art.content, ontology, root_system_id, potentially_stale)


def parse_documentation_tracks(
    artifacts: Sequence[IngestedArtifact],
    ontology: ArchitectureOntology,
    root_system_id: str,
) -> DocReconciliationContext:
    """Parse docs into Track A (Hard Contracts & Diagrams) and Track B (Prose Intent & ADRs)."""
    ctx = DocReconciliationContext()
    code_mtimes = [
        float(a.metadata["mtime"])
        for a in artifacts
        if a.artifact_type == "code" and isinstance(a.metadata.get("mtime"), (int, float))
    ]
    latest_code_mtime = max(code_mtimes) if code_mtimes else 0.0
    for art in artifacts:
        _process_doc_artifact(art, latest_code_mtime, ctx, ontology, root_system_id)
    _backfill_code_evidence(ontology)
    ctx.prior_prompt_context = _build_prior_prompt_context(ctx)
    return ctx
