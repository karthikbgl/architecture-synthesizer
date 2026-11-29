#!/usr/bin/env python3
"""Docs-as-Code & Archify-compatible architecture documentation compiler.

Reads the versioned Archify JSON IR snapshot (.archify/snapshots/<ver>/architecture.json),
validates schema conformance and file-level code evidence, introspects the live ArchSynth
PluginRegistry and FastAPI OpenAPI routes, and deterministically compiles:
  - README.md (GitHub-Flavored Markdown with Mermaid diagrams & technical reference)
  - readme.html (self-contained interactive HTML portal with Archify-style architecture explorer)

Usage:
  python scripts/docs_build.py                 # Validate & regenerate README.md + readme.html
  python scripts/docs_build.py --check         # CI drift gate: fail if docs or checksums are stale
  python scripts/docs_build.py --diff v0.1.0 v0.2.0  # Emit Before/Delta/After architecture diff
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_SRC = REPO_ROOT / "backend" / "src"
if str(BACKEND_SRC) not in sys.path:
    sys.path.insert(0, str(BACKEND_SRC))

from archsynth.config import Settings  # noqa: E402
from archsynth.main import create_app  # noqa: E402
from archsynth.plugins.registry import build_default_registry  # noqa: E402
from archsynth.utils.serialization import validate_json_schema  # noqa: E402

ARCHIFY_DIR = REPO_ROOT / ".archify"
SCHEMA_PATH = ARCHIFY_DIR / "schema" / "archify-ir.schema.json"
VERSIONS_PATH = ARCHIFY_DIR / "versions.json"
README_MD_PATH = REPO_ROOT / "README.md"
README_HTML_PATH = REPO_ROOT / "readme.html"
ARCHIFY_SVG_PATH = REPO_ROOT / "docs" / "archify-system-architecture.svg"
LIFE_OF_A_TOKEN_SVG_PATH = REPO_ROOT / "docs" / "life-of-a-token.svg"


def canonical_sha256(data: Any) -> str:
    """Compute deterministic SHA-256 digest of a JSON-serializable architecture IR."""
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def load_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def validate_archify_ir(ir: Dict[str, Any], repo_root: Path = REPO_ROOT) -> List[str]:
    """Validate Archify IR against JSON Schema, referential integrity, and real code evidence."""
    schema = load_json(SCHEMA_PATH)
    errors = validate_json_schema(ir, schema)

    boundary_ids = {b["id"] for b in ir.get("boundaries", [])}
    node_ids = {n["id"] for n in ir.get("nodes", [])}

    for node in ir.get("nodes", []):
        if node.get("boundary") not in boundary_ids:
            errors.append(f"Node {node['id']!r} references unknown boundary {node.get('boundary')!r}")
        for ev in node.get("evidence", []):
            ev_path = repo_root / ev["path"]
            if not ev_path.exists():
                errors.append(f"Node {node['id']!r} evidence file does not exist: {ev['path']}")

    for edge in ir.get("edges", []):
        if edge.get("from") not in node_ids:
            errors.append(f"Edge {edge['id']!r} references unknown source node {edge.get('from')!r}")
        if edge.get("to") not in node_ids:
            errors.append(f"Edge {edge['id']!r} references unknown target node {edge.get('to')!r}")

    return errors


def diff_snapshots(before_ir: Dict[str, Any], after_ir: Dict[str, Any]) -> Dict[str, Any]:
    """Compute Archify Before / Delta / After architecture diff between two version snapshots."""
    b_nodes = {n["id"]: n for n in before_ir.get("nodes", [])}
    a_nodes = {n["id"]: n for n in after_ir.get("nodes", [])}
    b_edges = {e["id"]: e for e in before_ir.get("edges", [])}
    a_edges = {e["id"]: e for e in after_ir.get("edges", [])}

    added_nodes = sorted(set(a_nodes) - set(b_nodes))
    removed_nodes = sorted(set(b_nodes) - set(a_nodes))
    modified_nodes = sorted(
        nid for nid in (set(a_nodes) & set(b_nodes)) if a_nodes[nid] != b_nodes[nid]
    )
    added_edges = sorted(set(a_edges) - set(b_edges))
    removed_edges = sorted(set(b_edges) - set(a_edges))

    return {
        "beforeVersion": before_ir.get("version"),
        "afterVersion": after_ir.get("version"),
        "delta": {
            "nodesAdded": added_nodes,
            "nodesRemoved": removed_nodes,
            "nodesModified": modified_nodes,
            "edgesAdded": added_edges,
            "edgesRemoved": removed_edges,
        },
    }


def introspect_runtime() -> Tuple[Dict[str, List[Dict[str, Any]]], List[Dict[str, str]]]:
    """Extract live plugin catalog and FastAPI routes directly from the Python codebase."""
    registry = build_default_registry(load_external_entry_points=False)
    descriptors = registry.list_descriptors()
    plugin_catalog: Dict[str, List[Dict[str, Any]]] = {
        cat: [d.model_dump(mode="json") for d in items] for cat, items in descriptors.items()
    }

    app = create_app(settings=Settings(env="test", database_url="sqlite:///:memory:"))
    openapi = app.openapi()
    endpoints: List[Dict[str, str]] = []
    for path, methods in sorted(openapi.get("paths", {}).items()):
        for method, spec in sorted(methods.items()):
            if method.lower() not in {"get", "post", "put", "patch", "delete"}:
                continue
            tags = ", ".join(spec.get("tags", []))
            endpoints.append(
                {
                    "method": method.upper(),
                    "path": path,
                    "tag": tags,
                    "summary": str(spec.get("summary") or spec.get("operationId") or ""),
                }
            )
    return plugin_catalog, endpoints


def render_mermaid_from_ir(ir: Dict[str, Any]) -> str:
    """Compile a clean, readable Mermaid flowchart directly from the validated Archify JSON IR."""
    lines = ["flowchart TB"]
    boundaries = sorted(ir["boundaries"], key=lambda b: b["layer"])
    nodes_by_boundary: Dict[str, List[Dict[str, Any]]] = {}
    for node in ir["nodes"]:
        nodes_by_boundary.setdefault(node["boundary"], []).append(node)

    for b in boundaries:
        bid = b["id"]
        lines.append(f'    subgraph {bid}["{b["label"]}"]')
        lines.append("        direction LR")
        for node in nodes_by_boundary.get(bid, []):
            nid = node["id"].replace("-", "_")
            lines.append(f'        {nid}["{node["label"]}"]')
        lines.append("    end")

    for edge in ir["edges"]:
        src = edge["from"].replace("-", "_")
        dst = edge["to"].replace("-", "_")
        lines.append(f'    {src} -->|"{edge["protocol"]}"| {dst}')
    return "\n".join(lines)


def _svg_trunc(text: str, limit: int) -> str:
    cleaned = text.strip()
    return cleaned if len(cleaned) <= limit else cleaned[: limit - 1].rstrip() + "…"


def render_archify_svg_from_ir(ir: Dict[str, Any], digest: str) -> str:
    """Compile a deterministic Archify-style layered SVG architecture diagram from verified IR."""
    boundaries = sorted(ir["boundaries"], key=lambda b: b["layer"])
    nodes_by_boundary: Dict[str, List[Dict[str, Any]]] = {}
    for node in ir["nodes"]:
        nodes_by_boundary.setdefault(node["boundary"], []).append(node)

    width = 1220
    pad_x = 32
    header_h = 74
    band_pad_x = 20
    band_top_pad = 42
    band_bottom_pad = 18
    band_gap = 28
    card_h = 84
    card_gap = 54

    node_pos: Dict[str, Tuple[float, float, float, float, str]] = {}
    band_svg: List[str] = []
    node_svg: List[str] = []

    cursor_y = float(header_h + 18)
    for b in boundaries:
        bid = b["id"]
        color = b.get("color", "#38bdf8")
        items = nodes_by_boundary.get(bid, [])
        if not items:
            continue

        count = len(items)
        inner_w = width - (pad_x * 2) - (band_pad_x * 2)
        card_w = min(350.0, (inner_w - card_gap * (count - 1)) / max(1, count))
        row_w = count * card_w + max(0, count - 1) * card_gap
        start_x = pad_x + band_pad_x + (inner_w - row_w) / 2.0

        band_h = band_top_pad + card_h + band_bottom_pad
        band_svg.append(
            f'<g class="archify-boundary">'
            f'<rect x="{pad_x}" y="{cursor_y:.1f}" width="{width - pad_x * 2}" height="{band_h:.1f}" '
            f'rx="12" fill="{color}" fill-opacity="0.06" stroke="{color}" stroke-opacity="0.45" stroke-width="1.5"/>'
            f'<rect x="{pad_x + 14}" y="{cursor_y + 10:.1f}" width="32" height="20" rx="6" '
            f'fill="{color}" fill-opacity="0.22" stroke="{color}" stroke-opacity="0.65" stroke-width="1"/>'
            f'<text x="{pad_x + 30}" y="{cursor_y + 24:.1f}" text-anchor="middle" '
            f'font-size="11" font-weight="700" fill="{color}">L{b["layer"]}</text>'
            f'<text x="{pad_x + 56}" y="{cursor_y + 24:.1f}" font-size="13" font-weight="700" '
            f'fill="{color}">{html.escape(b["label"])}</text>'
            f"</g>"
        )

        card_y = cursor_y + band_top_pad
        for idx, node in enumerate(items):
            cx = start_x + idx * (card_w + card_gap)
            node_pos[node["id"]] = (cx, card_y, card_w, float(card_h), color)
            kind_label = str(node.get("kind", "component")).upper()
            ev_count = len(node.get("evidence", []))
            title_chars = max(24, int((card_w - 92) / 7.2))
            tech_chars = max(28, int((card_w - 30) / 6.2))
            pill_w = max(56, len(kind_label) * 7 + 16)

            node_svg.append(
                f'<g class="archify-node">'
                f'<rect x="{cx:.1f}" y="{card_y:.1f}" width="{card_w:.1f}" height="{card_h}" rx="10" '
                f'fill="#0f172a" stroke="#334155" stroke-width="1.2"/>'
                f'<rect x="{cx:.1f}" y="{card_y:.1f}" width="5" height="{card_h}" rx="2.5" fill="{color}"/>'
                f'<rect x="{cx + card_w - pill_w - 10:.1f}" y="{card_y + 10:.1f}" width="{pill_w}" height="18" '
                f'rx="9" fill="{color}" fill-opacity="0.16" stroke="{color}" stroke-opacity="0.55" stroke-width="1"/>'
                f'<text x="{cx + card_w - pill_w / 2 - 10:.1f}" y="{card_y + 22.5:.1f}" text-anchor="middle" '
                f'font-size="9.5" font-weight="700" fill="{color}">{html.escape(kind_label)}</text>'
                f'<text x="{cx + 16:.1f}" y="{card_y + 26:.1f}" font-size="12.5" font-weight="700" '
                f'fill="#f8fafc">{html.escape(_svg_trunc(node["label"], title_chars))}</text>'
                f'<text x="{cx + 16:.1f}" y="{card_y + 47:.1f}" font-size="11" '
                f'fill="#94a3b8">{html.escape(_svg_trunc(node.get("technology", ""), tech_chars))}</text>'
                f'<text x="{cx + 16:.1f}" y="{card_y + 68:.1f}" font-size="10" font-weight="600" '
                f'fill="#34d399">✓ {ev_count} verified source file{"s" if ev_count != 1 else ""}</text>'
                f"</g>"
            )

        cursor_y += band_h + band_gap

    total_h = int(cursor_y + 12)
    edge_svg: List[str] = []
    for idx, edge in enumerate(ir["edges"]):
        src = node_pos.get(edge["from"])
        dst = node_pos.get(edge["to"])
        if not src or not dst:
            continue
        sx, sy, sw, sh, scol = src
        dx, dy, dw, dh, _ = dst
        if abs(sy - dy) < 10:
            # Horizontal connector within same layer
            x1 = sx + sw if dx > sx else sx
            x2 = dx if dx > sx else dx + dw
            y1 = sy + sh / 2.0
            y2 = dy + dh / 2.0
            mid_x = (x1 + x2) / 2.0
            mid_y = y1 - 12.0
            path_d = f"M {x1:.1f} {y1:.1f} Q {mid_x:.1f} {mid_y:.1f} {x2:.1f} {y2:.1f}"
        else:
            x1 = sx + sw / 2.0 + ((idx % 3) - 1) * 14.0
            y1 = sy + sh if dy > sy else sy
            x2 = dx + dw / 2.0 + ((idx % 3) - 1) * 10.0
            y2 = dy if dy > sy else dy + dh
            ctrl_y = (y1 + y2) / 2.0
            mid_x = (x1 + x2) / 2.0
            mid_y = ctrl_y
            path_d = f"M {x1:.1f} {y1:.1f} C {x1:.1f} {ctrl_y:.1f} {x2:.1f} {ctrl_y:.1f} {x2:.1f} {y2:.1f}"

        proto = _svg_trunc(str(edge.get("protocol", "")), 22)
        edge_svg.append(
            f'<path d="{path_d}" fill="none" stroke="{scol}" stroke-opacity="0.65" '
            f'stroke-width="1.6" marker-end="url(#archify-arrow)"/>'
        )
        if proto:
            pw = max(46, len(proto) * 6 + 14)
            edge_svg.append(
                f'<rect x="{mid_x - pw / 2:.1f}" y="{mid_y - 9:.1f}" width="{pw}" height="18" rx="9" '
                f'fill="#0b1120" stroke="#334155" stroke-width="1"/>'
                f'<text x="{mid_x:.1f}" y="{mid_y + 3.5:.1f}" text-anchor="middle" '
                f'font-size="9.5" font-weight="600" fill="#cbd5e1">{html.escape(proto)}</text>'
            )

    return "\n".join(
        [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {total_h}" '
            f'width="{width}" height="{total_h}" role="img" '
            f'aria-label="ArchSynth System Architecture (Verified Archify IR)">',
            "  <defs>",
            '    <pattern id="archify-dots" width="24" height="24" patternUnits="userSpaceOnUse">',
            '      <circle cx="2" cy="2" r="1" fill="#1e293b"/>',
            "    </pattern>",
            '    <marker id="archify-arrow" viewBox="0 0 10 10" refX="8" refY="5" '
            'markerWidth="6" markerHeight="6" orient="auto-start-reverse">',
            '      <path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="#94a3b8"/>',
            "    </marker>",
            "  </defs>",
            f'  <rect width="{width}" height="{total_h}" rx="16" fill="#0b1120"/>',
            f'  <rect width="{width}" height="{total_h}" rx="16" fill="url(#archify-dots)"/>',
            f'  <rect x="0.75" y="0.75" width="{width - 1.5}" height="{total_h - 1.5}" rx="16" '
            f'fill="none" stroke="#1e293b" stroke-width="1.5"/>',
            '  <g font-family="Inter, -apple-system, BlinkMacSystemFont, \'Segoe UI\', Roboto, sans-serif">',
            f'    <text x="{pad_x}" y="34" font-size="18" font-weight="800" fill="#f8fafc">'
            f"{html.escape(ir['project']['name'])} — System Architecture</text>",
            f'    <text x="{pad_x}" y="54" font-size="11.5" fill="#94a3b8">'
            f"Archify IR {html.escape(ir['version'])} · Verified Source-to-Architecture Blueprint · "
            f"SHA-256 {digest[:16]}</text>",
            f'    <line x1="{pad_x}" y1="{header_h}" x2="{width - pad_x}" y2="{header_h}" '
            f'stroke="#1e293b" stroke-width="1"/>',
            *[f"    {line}" for line in band_svg],
            *[f"    {line}" for line in edge_svg],
            *[f"    {line}" for line in node_svg],
            "  </g>",
            "</svg>",
            "",
        ]
    )


LIFE_OF_A_TOKEN_STAGES: List[Dict[str, Any]] = [
    {
        "step": 1,
        "title": "Project Onboarding and Template Inheritance",
        "tokenBudget": "No LLM call",
        "summary": (
            "A Super Admin defines approved project templates with the model provider, guardrails, "
            "and output standard. When a team starts a new project, it selects one of those templates "
            "and connects its repositories, documentation, and diagrams."
        ),
        "whatHappens": [
            "Each new project inherits its model provider, ontology engine, guardrails, and export format from the chosen template so engineers do not have to configure them manually.",
            "When Local Mode is turned off in Super Admin settings, saving a configuration requires a valid API key and a successful connectivity check against the language model.",
            "The ingestion service reads four source channels: source code repositories, documentation and wikis, architecture diagrams, and project chat messages.",
        ],
        "outputArtifact": "A normalized stream of ingested artifacts tagged with their source channel and file path.",
    },
    {
        "step": 2,
        "title": "Deterministic Static Parsing",
        "tokenBudget": "No LLM call",
        "summary": (
            "Before sending any prompt to a language model, six specialized static parsers inspect "
            "the repository in parallel to build a verified baseline of ground-truth facts."
        ),
        "whatHappens": [
            "The AST parser strips internal method bodies to shrink source files into compact interface stubs while keeping imports, class definitions, route handlers, dependency injection, and docstrings intact.",
            "The dependency and infrastructure scanner inspects package manifests, Docker Compose files, and Terraform modules to record frameworks, third-party SDKs, message brokers, and runtime services.",
            "The database schema parser reads SQL DDL migrations, SQLAlchemy models, Prisma schemas, and Drizzle definitions to extract tables, columns, primary keys, foreign keys, and an entity-relationship diagram.",
            "The control flow engine builds intra-procedural basic-block graphs on demand so engineers can inspect cyclomatic complexity and catch database or network calls inside loops.",
            "The documentation parser separates machine-readable contracts such as OpenAPI, AsyncAPI, Protobuf, GraphQL, and Mermaid diagrams from prose Architecture Decision Records, skipping boilerplate files like licenses and changelogs.",
        ],
        "outputArtifact": "A verified ontology graph backed by a Fact Manifest, database schemas, and parsed documentation contracts.",
    },
    {
        "step": 3,
        "title": "Context Compression and Packet Assembly",
        "tokenBudget": "Input context packet",
        "summary": (
            "Passing an entire raw repository into a language model wastes tokens and increases "
            "hallucinations. Instead, the pipeline packs only compressed interface stubs, verified "
            "facts, and key documentation into bounded context packets."
        ),
        "whatHappens": [
            "Files are grouped by deployable boundary or folder cluster using markers such as Dockerfiles, package manifests, and import graphs.",
            "The root README and relevant Architecture Decision Records are attached as domain context so the model understands the intended architectural style before reading the code stubs.",
            "Input guardrails redact secrets and personal data, block prompt-injection attempts, and enforce strict context size limits before the request leaves the server.",
        ],
        "outputArtifact": "Grounded, size-bounded context packets ready for model synthesis.",
    },
    {
        "step": 4,
        "title": "Language Model Synthesis and Classification",
        "tokenBudget": "Model inference step",
        "summary": (
            "The configured language model reasons over the compressed context packets to infer "
            "business intent, architectural patterns, domain boundaries, and applicable TOGAF BAITS views."
        ),
        "whatHappens": [
            "The model groups technical modules into coherent business domains, sub-domains, logical services, and deployable microservices.",
            "Each TOGAF BAITS lens across Business, Application, Information, Technology, and Security is classified as primary, applicable, or optional with a short explanation.",
            "Key components are assigned semantic tiers such as Frontend UI, Backend Service, Database, Event Broker, or Infrastructure.",
            "If the model is unreachable or Local Mode is enabled, the pipeline falls back cleanly to deterministic static estimates without blocking the workspace.",
        ],
        "outputArtifact": "An enriched ontology with TOGAF BAITS classifications and domain-to-microservice mappings.",
    },
    {
        "step": 5,
        "title": "Verification, Guardrails, and Drift Reconciliation",
        "tokenBudget": "No LLM call",
        "summary": (
            "Every claim returned by the language model is checked against the static AST index and "
            "dependency manifest, then reconciled against the project documentation to detect architecture drift."
        ),
        "whatHappens": [
            "Confirmed Architecture highlights components supported by both source code evidence and documentation evidence.",
            "Shadow Architecture surfaces undocumented reality: components, SDKs, or services that exist in code or infrastructure but are missing from the documentation.",
            "Documentation Drift flags stale claims in READMEs, ADRs, or diagrams that no longer exist in the codebase.",
            "Output guardrails verify grounding citations, redact any leaked sensitive values, and validate the final output against the target schema.",
        ],
        "outputArtifact": "A dual-provenance drift report and a schema-validated architecture blueprint.",
    },
    {
        "step": 6,
        "title": "Interactive Workspace Views, Specs, and Telemetry",
        "tokenBudget": "Tracked in Observability",
        "summary": (
            "The verified architecture is rendered into interactive visual views and downloadable "
            "specifications, while every model call is recorded for cost, latency, and quality monitoring."
        ),
        "whatHappens": [
            "Teams explore 2D and 3D layered diagrams, domain and microservice mappings, database ER diagrams, and on-demand control flow or deep-dive inspectors.",
            "The Specs and Export step produces clean Structurizr, FINOS CALM, and C4 specifications in JSON, YAML, or Markdown for copying or downloading.",
            "Project members can inspect telemetry for their own project, while Super Admins see an overall cross-project telemetry table.",
        ],
        "outputArtifact": "Interactive architecture views, downloadable specifications, and auditable telemetry traces.",
    },
]

LIFE_OF_A_TOKEN_LAYERS: List[Dict[str, Any]] = [
    {
        "id": "frontend",
        "label": "Front End",
        "accent": "#3b82f6",
        "baitsTarget": "Application: Front End",
        "compressionBadge": "AST Interface Stubs",
        "inputs": "The parser reads package.json manifests, React, Vue, Next.js, Angular, and Svelte source files, and Vite or Webpack build configurations.",
        "inputChips": ["package.json", "*.tsx / *.jsx", "vite.config.ts", "routes / pages"],
        "staticExtraction": "It identifies single-page or server-rendered application boundaries, component trees, client routes, and outbound fetch or axios calls.",
        "extractedChips": ["App Container", "Component Tree", "Outbound API Calls", "UI Framework"],
        "validations": [
            "Checks that outbound HTTP calls match discovered backend route handlers.",
            "Filters out test files, storybook fixtures, and build artifacts before building the prompt.",
            "Verifies that every cited file path exists in the parsed AST index.",
        ],
        "outputs": ["Front End Lens", "Frontend-to-API Edges", "Frontend UI Tier"],
        "llmContext": "The language model maps user-facing pages to backend API contracts, labels UI components clearly, and activates the Front End lens.",
    },
    {
        "id": "backend",
        "label": "Back End",
        "accent": "#8b5cf6",
        "baitsTarget": "Application: Back End",
        "compressionBadge": "AST Stubs + Control Flow",
        "inputs": "The parser reads Python (FastAPI, Django, Flask), Node.js (Express, NestJS), Go, and Java or Spring backend source files.",
        "inputChips": ["pyproject.toml / go.mod", "routes / controllers", "services / repos", "AST stubs"],
        "staticExtraction": "It generates compressed AST interface stubs, extracts REST and RPC routes, maps service and repository classes, and builds control flow graphs.",
        "extractedChips": ["Interface Stubs", "Route Contracts", "Control Flow Graph", "Complexity Metrics"],
        "validations": [
            "Flags database or network I/O calls inside loops as potential N+1 performance risks.",
            "Deduplicates API endpoints that appear at both the container and component levels.",
            "Cross-checks claimed third-party SDKs against the verified dependency manifest.",
        ],
        "outputs": ["Domain & Microservice Map", "Control Flow Inspector", "Backend Service Tier"],
        "llmContext": "The language model infers architectural patterns such as hexagonal or layered design, groups modules into domains and sub-domains, and powers on-demand code deep dives.",
    },
    {
        "id": "database",
        "label": "Database",
        "accent": "#f59e0b",
        "baitsTarget": "Information: Database",
        "compressionBadge": "Static Schema Extraction",
        "inputs": "The parser reads SQL DDL migrations, SQLAlchemy ORM models, Prisma schema files, and Drizzle table definitions.",
        "inputChips": ["*.sql migrations", "SQLAlchemy models.py", "schema.prisma", "drizzle schema.ts"],
        "staticExtraction": "It extracts tables, columns, data types, primary and foreign keys, nullability rules, and generates a Mermaid entity-relationship diagram.",
        "extractedChips": ["Tables & Columns", "Primary & Foreign Keys", "Cardinality", "Mermaid ER Diagram"],
        "validations": [
            "Checks that foreign-key references point to tables discovered in the schema.",
            "Validates column types along with NOT NULL and UNIQUE constraints.",
            "Nests discovered table entities cleanly under their parent database asset.",
        ],
        "outputs": ["ER Diagram Inspector", "Database Architecture Lens", "Database Tier"],
        "llmContext": "The language model uses the verified tables to confirm which services own which data stores and activates the Database Architecture lens.",
    },
    {
        "id": "event",
        "label": "Event-Driven",
        "accent": "#ec4899",
        "baitsTarget": "Application: Event-Driven",
        "compressionBadge": "Contract & Broker Scanner",
        "inputs": "The parser reads AsyncAPI specs along with Kafka, RabbitMQ, SQS, PubSub, Celery, and webhook producers and consumers.",
        "inputChips": ["asyncapi.yaml", "Kafka / RabbitMQ", "SQS / PubSub", "Celery / Webhooks"],
        "staticExtraction": "It extracts message topics, queues, publish and subscribe edges, broker dependencies, and asynchronous worker signatures.",
        "extractedChips": ["Topics & Queues", "Producers", "Consumers", "Publish/Subscribe Edges"],
        "validations": [
            "Matches AsyncAPI channel definitions against actual code producers and consumers.",
            "Flags orphan topics or undocumented message brokers as Shadow Architecture.",
            "Confirms that referenced broker libraries exist in the dependency manifest.",
        ],
        "outputs": ["Event-Driven Lens", "Async Event Flow Edges", "Event Broker Tier"],
        "llmContext": "The language model traces asynchronous producer-to-consumer workflows, identifies retry or outbox patterns, and activates the Event-Driven lens.",
    },
    {
        "id": "infra",
        "label": "Infra & Cloud",
        "accent": "#0ea5e9",
        "baitsTarget": "Technology: Infra & Cloud",
        "compressionBadge": "Manifest & IaC Parser",
        "inputs": "The parser reads Dockerfiles, Docker Compose manifests, Kubernetes YAML, Helm charts, Terraform modules, and CI workflows.",
        "inputChips": ["Dockerfile", "docker-compose.yml", "k8s / Helm", "Terraform .tf"],
        "staticExtraction": "It extracts deployable containers, backing services such as Postgres or Redis, exposed ports, environment variables, and cloud SDKs.",
        "extractedChips": ["Deployable Units", "Infrastructure Services", "Ports & Networking", "Cloud SDKs"],
        "validations": [
            "Cross-checks container definitions against actual application source directories.",
            "Flags infrastructure services that run in code or IaC but are missing from architecture docs.",
            "Redacts secrets and tokens from environment templates before any prompt is assembled.",
        ],
        "outputs": ["Infrastructure & Cloud Lenses", "Runtime Topology", "Infrastructure Tier"],
        "llmContext": "The language model reconciles deployment topology against application services and activates the Infrastructure and Cloud Architecture lenses.",
    },
    {
        "id": "docs",
        "label": "Docs & ADRs",
        "accent": "#10b981",
        "baitsTarget": "Business & Drift Engine",
        "compressionBadge": "Contract & Heading Parser",
        "inputs": "The parser reads root README files, Architecture Decision Records in docs/adr, OpenAPI or Protobuf specs, and embedded Mermaid diagrams.",
        "inputChips": ["README.md", "docs/adr/*.md", "openapi.yaml / .proto", "Mermaid / PlantUML"],
        "staticExtraction": "It separates machine-readable contracts from heading-chunked prose decisions, filters boilerplate files, and checks documentation freshness.",
        "extractedChips": ["Hard Contracts", "ADR Decisions", "Reference Graph", "Freshness Tags"],
        "validations": [
            "Filters out changelogs, license files, and auto-generated boilerplate to save tokens.",
            "Compares documentation evidence against code evidence to detect architecture drift.",
            "Classifies findings into Confirmed Architecture, Shadow Architecture, and Documentation Drift.",
        ],
        "outputs": ["Drift & Evidence Report", "Business Glossary", "Grounded Citations"],
        "llmContext": "The language model uses ADRs and READMEs as high-level business context so technical folders receive accurate human-readable domain names.",
    },
]


def render_life_of_a_token_svg() -> str:
    """Render whiteboard-style parallel fan-out & convergence SVG for Life of a Token."""
    layers = [
        ("Front End", "#3b82f6", "package.json", "App Container", "Component Tree"),
        ("Back End", "#8b5cf6", "pyproject / go.mod", "Interface Stubs", "CFG + Routes"),
        ("Database", "#f59e0b", "*.sql / ORM", "Tables & Columns", "PK/FK ER Graph"),
        ("Event-Driven", "#ec4899", "asyncapi / Kafka", "Topics & Queues", "publishes_to"),
        ("Infra & Cloud", "#0ea5e9", "Docker / K8s / TF", "Deployable Units", "Infra & SDKs"),
        ("Docs & ADRs", "#10b981", "README / OpenAPI", "Hard Contracts", "ADR Priors"),
    ]
    lane_svg: List[str] = []
    for idx, (label, accent, inp, ext1, ext2) in enumerate(layers):
        cx = 125 + idx * 142
        bx = cx - 64
        lane_svg.append(
            f'<line x1="{cx}" y1="124" x2="{cx}" y2="168" stroke="#16a34a" stroke-width="1.8" '
            f'marker-end="url(#flow-arrow-green)" />'
            f'<rect x="{bx}" y="172" width="128" height="92" rx="11" fill="#ffffff" '
            f'stroke="{accent}" stroke-width="2" />'
            f'<text x="{cx}" y="196" text-anchor="middle" fill="{accent}" font-size="12.5" '
            f'font-weight="700">{html.escape(label)}</text>'
            f'<text x="{cx}" y="216" text-anchor="middle" fill="#334155" font-size="10">'
            f"{html.escape(inp)}</text>"
            f'<text x="{cx}" y="233" text-anchor="middle" fill="#0f172a" font-size="10">'
            f"↓ {html.escape(ext1)}</text>"
            f'<text x="{cx}" y="250" text-anchor="middle" fill="#475569" font-size="9.5">'
            f"{html.escape(ext2)}</text>"
            f'<line x1="{cx}" y1="264" x2="{cx}" y2="322" stroke="#16a34a" stroke-width="1.8" />'
        )
    out_svg: List[str] = []
    for x_pos, title, sub in [
        (170, "2D / 3D Diagrams", "TOGAF BAITS"),
        (376, "Domain & Microservice Map", "LLM + Static"),
        (584, "ER Schema & CFG", "Code Deep Dive"),
        (790, "Specs & Telemetry", "CALM · Structurizr · C4"),
    ]:
        out_svg.append(
            f'<line x1="{x_pos}" y1="778" x2="{x_pos}" y2="808" stroke="#16a34a" stroke-width="1.8" '
            f'marker-end="url(#flow-arrow-green)" />'
            f'<rect x="{x_pos - 92}" y="812" width="184" height="52" rx="10" fill="#ffffff" '
            f'stroke="#10b981" stroke-width="1.8" />'
            f'<text x="{x_pos}" y="835" text-anchor="middle" fill="#0f172a" font-size="12" '
            f'font-weight="700">{html.escape(title)}</text>'
            f'<text x="{x_pos}" y="852" text-anchor="middle" fill="#475569" font-size="10.5">'
            f"{html.escape(sub)}</text>"
        )
    return "\n".join(
        [
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 880" '
            'width="960" height="880" role="img" aria-label="Life of a Token Parallel Pipeline">',
            '  <rect x="0" y="0" width="960" height="880" rx="16" fill="#f8fafc" />',
            "  <defs>",
            '    <marker id="flow-arrow-green" viewBox="0 0 10 10" refX="7" refY="5" '
            'markerWidth="6" markerHeight="6" orient="auto-start-reverse">',
            '      <path d="M 0 1 L 8 5 L 0 9 z" fill="#16a34a" />',
            "    </marker>",
            "  </defs>",
            '  <g font-family="Inter, -apple-system, BlinkMacSystemFont, sans-serif">',
            '    <text x="120" y="28" fill="#15803d" font-size="13" font-style="italic">'
            "1. Project sources enter and fan out across 6 parallel deterministic parsers (0 LLM tokens)</text>",
            '    <rect x="330" y="54" width="300" height="38" rx="10" fill="#ffffff" '
            'stroke="#64748b" stroke-dasharray="6 4" stroke-width="1.5" />',
            '    <text x="480" y="78" text-anchor="middle" fill="#0f172a" font-size="13" '
            'font-weight="600">Ingest · Normalize · Filter Boilerplate</text>',
            '    <line x1="480" y1="92" x2="480" y2="124" stroke="#16a34a" stroke-width="2" />',
            '    <line x1="125" y1="124" x2="835" y2="124" stroke="#16a34a" stroke-width="2" />',
            '    <text x="500" y="114" fill="#15803d" font-size="12" font-style="italic">'
            "parallel fan-out across all 6 stack layers</text>",
            '    <rect x="44" y="138" width="872" height="160" rx="16" fill="none" '
            'stroke="#3b82f6" stroke-width="2" stroke-dasharray="8 4" />',
            '    <text x="60" y="156" fill="#2563eb" font-size="11.5" font-weight="700">'
            "PARALLEL STATIC PARSING (0 LLM TOKENS · RUNS EVEN OFFLINE)</text>",
            *[f"    {line}" for line in lane_svg],
            '    <line x1="125" y1="322" x2="835" y2="322" stroke="#16a34a" stroke-width="2" />',
            '    <line x1="480" y1="322" x2="480" y2="352" stroke="#16a34a" stroke-width="2" '
            'marker-end="url(#flow-arrow-green)" />',
            '    <rect x="430" y="356" width="100" height="30" rx="8" fill="#ffffff" '
            'stroke="#475569" stroke-width="1.6" />',
            '    <text x="480" y="376" text-anchor="middle" fill="#0f172a" font-size="13" '
            'font-weight="700">merge</text>',
            '    <text x="544" y="368" fill="#15803d" font-size="12" font-style="italic">'
            "all 6 parallel tracks converge into one unified</text>",
            '    <text x="544" y="384" fill="#15803d" font-size="12" font-style="italic">'
            "AST Index + FactManifest + DB Schemas + ADR Priors</text>",
            '    <rect x="96" y="404" width="796" height="346" rx="18" fill="none" '
            'stroke="#3b82f6" stroke-width="2" />',
            '    <path d="M 480 422 L 136 422 L 136 716 L 424 716" fill="none" stroke="#16a34a" '
            'stroke-width="2" marker-end="url(#flow-arrow-green)" />',
            '    <text x="150" y="544" fill="#15803d" font-size="11.5" font-style="italic">'
            "← static ground-truth bypass</text>",
            '    <text x="150" y="560" fill="#15803d" font-size="11.5" font-style="italic">'
            "(skips LLM so hard facts</text>",
            '    <text x="150" y="576" fill="#15803d" font-size="11.5" font-style="italic">'
            "can never be hallucinated)</text>",
            '    <line x1="480" y1="386" x2="480" y2="438" stroke="#16a34a" stroke-width="2" '
            'marker-end="url(#flow-arrow-green)" />',
            '    <rect x="250" y="442" width="460" height="44" rx="10" fill="#ffffff" '
            'stroke="#64748b" stroke-dasharray="6 4" stroke-width="1.5" />',
            '    <text x="480" y="469" text-anchor="middle" fill="#0f172a" font-size="13" '
            'font-weight="600">Input Guardrails &amp; Bounded Context Packet</text>',
            '    <line x1="480" y1="486" x2="480" y2="520" stroke="#16a34a" stroke-width="2" '
            'marker-end="url(#flow-arrow-green)" />',
            '    <text x="496" y="508" fill="#15803d" font-size="12" font-style="italic">'
            "only block that spends LLM tokens</text>",
            '    <rect x="250" y="524" width="460" height="72" rx="14" fill="#ffffff" '
            'stroke="#f97316" stroke-width="2.2" />',
            '    <text x="480" y="551" text-anchor="middle" fill="#ea580c" font-size="14.5" '
            'font-weight="700">LLM Synthesis · TOGAF BAITS &amp; Domain Estimation</text>',
            '    <text x="480" y="573" text-anchor="middle" fill="#334155" font-size="11.5">'
            "Domains → Sub-Domains → Services → Microservices + Semantic Tiers</text>",
            '    <line x1="480" y1="596" x2="480" y2="626" stroke="#16a34a" stroke-width="2" '
            'marker-end="url(#flow-arrow-green)" />',
            '    <rect x="250" y="630" width="460" height="44" rx="10" fill="#ffffff" '
            'stroke="#64748b" stroke-dasharray="6 4" stroke-width="1.5" />',
            '    <text x="480" y="657" text-anchor="middle" fill="#0f172a" font-size="13" '
            'font-weight="600">Output Guardrails &amp; Schema Validation</text>',
            '    <line x1="480" y1="674" x2="480" y2="698" stroke="#16a34a" stroke-width="2" '
            'marker-end="url(#flow-arrow-green)" />',
            '    <rect x="428" y="702" width="104" height="28" rx="8" fill="#ffffff" '
            'stroke="#475569" stroke-width="1.6" />',
            '    <text x="480" y="721" text-anchor="middle" fill="#0f172a" font-size="12.5" '
            'font-weight="700">reconcile</text>',
            '    <text x="546" y="714" fill="#15803d" font-size="12" font-style="italic">'
            "static ground truth merges back → Confirmed,</text>",
            '    <text x="546" y="729" fill="#15803d" font-size="12" font-style="italic">'
            "Shadow Architecture &amp; Documentation Drift</text>",
            '    <line x1="480" y1="730" x2="480" y2="778" stroke="#16a34a" stroke-width="2" />',
            '    <line x1="170" y1="778" x2="790" y2="778" stroke="#16a34a" stroke-width="2" />',
            *[f"    {line}" for line in out_svg],
            "  </g>",
            "</svg>",
        ]
    ) + "\n"


def render_readme_md(
    ir: Dict[str, Any],
    versions: Dict[str, Any],
    digest: str,
    plugins: Dict[str, List[Dict[str, Any]]],
    endpoints: List[Dict[str, str]],
) -> str:
    """Compile deeply technical, Docs-as-Code README.md from verified IR + live runtime metadata."""
    total_plugins = sum(len(v) for v in plugins.values())

    plugin_rows: List[str] = []
    for cat, items in plugins.items():
        for item in items:
            schema_props = list((item.get("config_schema", {}).get("properties") or {}).keys())
            cfg_str = ", ".join(f"`{k}`" for k in schema_props[:5]) or "_none_"
            plugin_rows.append(
                f"| `{cat}` | `{item['name']}` | {item['display_name']} | {item['description']} | {cfg_str} |"
            )

    endpoint_rows = [
        f"| `{ep['method']}` | `{ep['path']}` | `{ep['tag']}` | {ep['summary']} |"
        for ep in endpoints
    ]

    evidence_rows: List[str] = []
    for node in ir["nodes"]:
        files = ", ".join(f"`{ev['path']}`" for ev in node["evidence"])
        evidence_rows.append(
            f"| **{node['label']}** | `{node['boundary']}` | {node['technology']} | {files} |"
        )

    adr_blocks = [
        f"### {adr['id']}: {adr['title']} (`{adr['status']}`)\n"
        f"- **Decision**: {adr['decision']}\n"
        f"- **Rationale**: {adr['rationale']}"
        for adr in ir["adrs"]
    ]

    version_rows = [
        f"| `{v['version']}` | {v['date']} | `{v['snapshotPath']}` | `{v.get('sha256') or digest[:12]}` | {v['summary']} |"
        for v in versions["versions"]
    ]

    return f"""<!-- AUTO-GENERATED BY scripts/docs_build.py FROM .archify/snapshots/{ir['version']}/architecture.json -->
<!-- DO NOT EDIT MANUALLY — update the Archify IR snapshot or source docstrings and run `make docs` -->

# {ir['project']['name']}

> **Architecture Version:** `{ir['version']}` · **Archify IR Schema:** `{ir['schemaVersion']}` · **Snapshot SHA-256:** `{digest[:16]}` · **Interactive Portal:** Open [`readme.html`](./readme.html) in any browser

{ir['project']['summary']}

---

## 1. System Architecture (Verified Archify IR)

Every architectural node below is backed by real, CI-verified source file evidence in [`.archify/snapshots/{ir['version']}/architecture.json`](./.archify/snapshots/{ir['version']}/architecture.json) and rendered directly in Archify blueprint style (interactive explorer in [`readme.html`](./readme.html)).

![{ir['project']['name']} System Architecture (Verified Archify IR)](./docs/archify-system-architecture.svg)

### Component-to-Code Evidence Matrix

| Component | Layer / Boundary | Technology Stack | Verified Code Evidence |
| :--- | :--- | :--- | :--- |
{chr(10).join(evidence_rows)}

---

## 2. Plug-and-Play Plugin Architecture ({total_plugins} Built-in Plugins + `entry_points`)

Every pipeline stage is decoupled behind typed Abstract Base Classes (`backend/src/archsynth/plugins/base.py`) and registered dynamically via `PluginRegistry`. Third-party Python packages can register custom connectors, LLM providers, ontology engines, evaluators, or output targets using standard `pyproject.toml` `[project.entry-points."archsynth.*"]` groups.

Each plugin exposes a Pydantic v2 JSON Schema (`GET /api/v1/plugins`) consumed directly by React's [`PluginConfigForm.tsx`](./frontend/src/components/PluginConfigForm.tsx) — **zero duplicated forms across UI or CLI**.

| Category | Plugin ID | Display Name | Responsibility | Config Schema Keys |
| :--- | :--- | :--- | :--- | :--- |
{chr(10).join(plugin_rows)}

---

## 3. Semantic Architecture Ontology & Evaluation Modules

Instead of brittle source-to-target translation ($M \\times N$), all 7 input connectors normalize into a canonical **Semantic Architecture Ontology** (`backend/src/archsynth/domain/ontology.py`) implementing a 5-stage lifecycle:

1. **Discover**: Deterministic static analyzers (Python AST, FastAPI routes, SQLAlchemy/Redis/Kafka imports, `package.json`, `pyproject.toml`, `docker-compose.yml`, SQL `CREATE TABLE`, Word `.docx`, Confluence HTML, `defusedxml` SVG, Mermaid/PlantUML) plus optional multimodal LLM enrichment.
2. **Ground**: Links entities (`Actor`, `SoftwareSystem`, `Container`, `Component`, `DataAsset`, `Interface`, `Control`, `Metric`) to certified enterprise `BusinessTerm` definitions and lineage.
3. **Validate**: Checks referential integrity, dangling parents/relations, orphan nodes, and certification coverage ratio.
4. **Expose**: Projects the ontology into schema-validated **C4**, **Structurizr**, **CALM 1.0**, or **Ontology JSON-LD** serialized as **JSON** or **YAML** per project.
5. **Learn**: Persists architect certifications (`POST .../entities/{{id}}/certify`) and curated glossary terms back into versioned ontology snapshots.

### External Auto-Ontology Integration (`nvidia_auto_ontology`)
- **Dual Integration Mode**: Connects via SSRF-safe `SafeHttpClient` to an external auto-ontology service (`AUTO_ONTOLOGY_BASE_URL`, `AUTO_ONTOLOGY_API_TOKEN`) supporting `check_readiness`, `ingestion/compile`, `terms/search`, `questions/check-answerable`, and `questions/ask`, and automatically detects if the optional `auto_ontology` Python SDK is installed.
- **pgvector Overlay**: Run `docker compose -f docker-compose.yml -f docker-compose.nvidia.yml up` to launch PostgreSQL with `pgvector/pgvector:pg16` for vector-backed ontology search.

### Ontology Evaluation Suite (`nvidia_auto_ontology_eval`)
Supports four deterministic and LLM-assisted evaluation workflows:
- **Dual-Arm Comparative Benchmark** (`POST /api/v1/projects/{{id}}/eval/dual-arm`, `archsynth eval benchmark`): Compares a **Control Arm** (raw ungrounded source/schema text) against a **Treatment Arm** (ontology-grounded certified context) and reports exact accuracy & score delta.
- **Retrieval Benchmark** (`POST /api/v1/projects/{{id}}/eval/retrieval`, `archsynth eval retrieval`): Measures `Precision@K`, `Recall@K`, and `MRR`.
- **Standalone Judge / Re-Scorer** (`POST /api/v1/projects/{{id}}/eval/judge`, `archsynth eval judge-csv <file.csv>`): Deterministic execution/token-F1 + optional LLM judge scoring CSV/JSON evaluation outputs with zero database dependency.
- **Skill Pack Benchmark** (`evaluate_skill_pack`): Measures Precision, Recall, F1, and F1 lift of detected patterns, adapters, and domains with vs. without declarative Skill Packs enabled.

### How Information Is Parsed and Reconciled (Life of a Token)

![Life of a Token — Parallel Static Parsing, LLM Synthesis, and Drift Reconciliation](./docs/life-of-a-token.svg)

ArchSynth combines six parallel deterministic static parsers with evidence-grounded language model synthesis so that every architectural claim is backed by verifiable source evidence.

1. **Stage 1 — Parallel Deterministic Static Parsing (Zero LLM Tokens)**:
   - **Code Hierarchy and AST Compression** (`hierarchy_builder.py`, `extract_interfaces.py`, `treesitter_networkx_analyzer.py`): The code parser walks single repositories, monorepos (`frontend/`, `backend/`, `services/*`, `apps/*`, `packages/*`), and multi-repo sources to map systems, services, components, and API endpoints. It strips internal function bodies into compact interface stubs while preserving imports, classes, routes, and docstrings.
   - **Dependency and Infrastructure Fact Manifest** (`fact_manifest.py`): The manifest scanner reads `package.json`, `pyproject.toml`, `requirements.txt`, `go.mod`, `docker-compose.yml`, Terraform files, and source imports to record frameworks, commercial SDKs, infrastructure services, and exact `file:line` pattern tags.
   - **Database Schema Discovery** (`db_schema_parser.py`): The schema parser reads SQL DDL migrations, SQLAlchemy ORM models, Prisma schemas, and Drizzle definitions to extract tables, columns, primary keys, foreign keys, and a Mermaid entity-relationship diagram.
   - **Control Flow Graph Engine** (`cfg_builder.py`): When an engineer inspects a component, the CFG builder constructs an intra-procedural basic-block graph (`if/else`, loops, exception handlers, returns), calculates cyclomatic complexity, and flags database or network calls inside loops as N+1 risks.
   - **Two-Track Documentation Parser** (`doc_contract_parser.py`): Machine-readable contracts (`openapi.yaml`, `asyncapi.yaml`, `.proto`, `.graphql`, and embedded Mermaid diagrams) are parsed directly into typed nodes and edges, while prose READMEs and Architecture Decision Records (`docs/adr/*.md`) are chunked by heading with boilerplate filtered out and stale files flagged.
2. **Stage 2 — Context Compression and Language Model Synthesis** (`map_reduce_pipeline.py`, `architecture_lenses.py`):
   - All six parallel static tracks merge into a bounded context packet anchored by root READMEs, ADR summaries, and the Fact Manifest.
   - The configured language model infers business domains, sub-domains, services, and microservices, classifies applicable TOGAF BAITS lenses, and assigns semantic tiers to key components. When Local Mode is active or the model is unavailable, the pipeline falls back to deterministic static estimates.
3. **Stage 3 — Cross-Layer Stitching and Verification Guardrails** (`drift_reconciler.py`):
   - Outbound frontend HTTP calls (`fetch` and `axios`) are stitched directly to matching backend route handlers, and duplicate APIs across container and component levels are collapsed into one canonical record.
   - Every file path and third-party integration cited by the model is checked against the static AST index and Fact Manifest so ungrounded claims are downgraded or removed.
4. **Stage 4 — Architecture Drift Detection and On-Demand Deep Dive**:
   - The static ground-truth bypass merges back with the synthesized graph to separate **Confirmed Architecture** (present in both code and docs), **Shadow Architecture** (present in code or infrastructure but missing from docs), and **Documentation Drift** (claimed in docs but missing from code).
   - Engineers can inspect any component's control flow graph via `GET /api/v1/projects/{{id}}/ontology/entities/{{entity_id}}/cfg` or run an on-demand source deep dive via `POST /api/v1/projects/{{id}}/ontology/entities/{{entity_id}}/deep-dive`.

### Dual-Lens Map-Reduce, Declarative Skill Packs & C4 Parallel Split
- **Two-Stage Map-Reduce Pipeline** (`backend/src/archsynth/utils/map_reduce_pipeline.py`): Filters noise (`tests/`, `utils/`, `migrations/`), strips Python/TS/Go/Java function bodies into AST interface stubs (`extract_interfaces.py`), clusters microservices/domains by deployment markers & coupling (`domain_clustering.py`), and runs Stage-1 per-service JSON summarization before Stage-2 system synthesis.
- **Declarative Skill Registry** (`PluginCategory.SKILLS`, `backend/src/archsynth/skills/`): Four built-in YAML-frontmatter Markdown skill packs (`tech-stack-runtime`, `business-domain-ddd`, `adapter-and-integration-patterns`, `system-design-patterns`) plus custom `.archsynth/skills/*.md` overrides and `entry_points` (`archsynth.skills`). Uses **Stage-0 deterministic triggering** (zero LLM tokens when unmatched) and strict `file[:line]` provenance grounding that discards ungrounded claims.
- **3-Pass Dual-Lens Analyzer & Alignment Matrix** (`backend/src/archsynth/utils/dual_lens_analyzer.py`):
  1. **Pass 1 (Technical Lens)**: Classifies directory topology (`layered_technical`, `hexagonal_clean`, `vertical_slice_domain`, `microservices`) and detects Repository/Event/GoF patterns, Anemic DTOs, God Objects, and Leaky Abstractions.
  2. **Pass 2 (Business Domain Lens)**: Strips technical suffixes (`Service`, `Controller`, `Repository`, `DTO`, etc.) to cluster folder-agnostic Business Domains.
  3. **Pass 3 (Cross-Lens Reconciliation)**: Produces an **Alignment Matrix** diagnosing *Aligned Bounded Contexts*, *Scattered Domains*, *Overloaded Services*, and *Leaky Abstractions* in the UI.
- **C4 Parallel-Column Split & Persona-Scoped Architecture Lens UI**: Renders **APIs & Interfaces | Containers & Services | Components & Modules** side-by-side in parallel columns (between System Context above and Data Stores & Controls below), deduplicates runs to 1 latest view per Architect Persona (`6/6`), and supports on-demand single-persona generation and a collapsible right chat dock.

### Pluggable 4-Gate Guardrails Adapter Architecture (`PluginCategory.GUARDRAILS`)
Every project selects a pluggable guardrail adapter — **Native 4-Gate Guardrails** (`native_guardrails`), **Programmable Guardrails Server** (`nemo_guardrails`), **Safety Classifier Guardrails** (`llama_guard`), or any **BYO adapter** (`entry_points` `"archsynth.guardrails"`) — enforcing four defense-in-depth gates:
1. **Gate 1 — Ingestion** (`source_service.py`): PII & secret redaction, malicious payload stripping (`<script>`, hidden instruction comments, zero-width obfuscation), and RBAC metadata tagging.
2. **Gate 2 — Input** (`conversation_service.py`): Prompt injection / jailbreak detection, architecture scope & blocked-topic checks, and user RBAC filter context (short-circuiting with a safe refusal before retrieval).
3. **Gate 3 — Context**: User RBAC filtering on retrieved ontology chunks, confidence threshold filtering, indirect prompt-injection sanitization, `<untrusted_context>` delimiter isolation, and context token/char caps.
4. **Gate 4 — Output**: Grounding/hallucination checks, provenance citation enforcement, output PII/policy filtering, and safe fallback on failure.

### Enterprise Directory RBAC (`PluginCategory.IDENTITY`), Soft-Delete & User Preferences
- **Super User (`admin`) vs. Architect vs. Viewer**: Pluggable identity adapters (**Local**, **LDAP / Active Directory**, **OIDC / Entra ID / Okta**, or BYO via `entry_points` `"archsynth.identity"`) with Just-In-Time (JIT) user provisioning and automatic group-to-RBAC role sync on every login (`GET /api/v1/auth/providers`, `POST /api/v1/auth/login`).
- **Super-User-Only Soft Delete**: Project deletion (`DELETE /api/v1/projects/{{id}}`) is restricted strictly to **Super Users (`admin`)** and performs a non-destructive soft delete (`deleted_at`, `deleted_by`, `project.soft_delete` audit event).
- **Per-User Preferences** (`GET/PATCH /api/v1/auth/me/preferences`): Every user persists their own theme, UI density (`comfortable` / `compact`), default Architecture Persona, diagram framework, 3D visualizer (`3D Layered` / `3D Code City` / `Tree-sitter + NetworkX`), output target/format, and chat dock visibility.

---

## 4. Access Surfaces: REST API, Full CLI & React UI

### 4.1 Live REST API Reference ({len(endpoints)} Endpoints)
All `/api/v1/*` project endpoints enforce Bearer JWT authentication (`HS256`/`HS384`/`HS512`) and RBAC roles (`admin`, `architect`, `viewer`).

| Method | Path | Tag | Operation |
| :--- | :--- | :--- | :--- |
{chr(10).join(endpoint_rows)}

### 4.2 Full `archsynth` CLI Reference (Local + Remote Parity)
The Typer CLI (`backend/src/archsynth/cli/app.py`) reuses the exact same service layer in offline **local mode** (default) or targets a live server via `--api-url https://... --token <jwt>`.

```bash
# Inspect registered plugins & JSON Schemas
archsynth plugins list [--category sources|ontology|eval|llm|outputs|serializers]

# Manage RBAC accounts & JWT login
archsynth auth register --email arch@org.io --name "Lead Architect" --password "..." --role architect
archsynth auth login --email arch@org.io --password "..."

# Create & configure a project
archsynth project create --name "Payments Platform" --target calm --format yaml \\
  --llm mock --ontology-engine nvidia_auto_ontology --eval-engine nvidia_auto_ontology_eval

# Attach sources (local folder, GitHub, GitLab, Confluence, Word/Markdown, diagrams)
archsynth source add <project_id> --plugin local_folder --label "Core Repo" --config '{{"path": "."}}'
archsynth source add <project_id> --plugin github --label "GH Repo" --config '{{"owner": "org", "repo": "api"}}'

# Conversational architecture capture
archsynth chat send <project_id> -m "Customer calls Payment API which persists in Ledger Database with JWT RBAC"

# Ontology lifecycle & NVIDIA auto-ontology-eval
archsynth ontology discover <project_id> --engine nvidia_auto_ontology
archsynth ontology validate <project_id>
archsynth ontology query <project_id> -q "Ledger Database"
archsynth eval benchmark <project_id> --engine nvidia_auto_ontology_eval
archsynth eval retrieval <project_id> --engine nvidia_auto_ontology_eval
archsynth eval judge-csv ./eval_results.csv

# Synthesize schema-validated C4 / Structurizr / CALM / Ontology JSON-LD
archsynth synthesize <project_id> --target calm --format yaml --out architecture.yaml

# 12-Factor admin commands
archsynth admin migrate
archsynth admin seed-admin --email admin@org.io --password "..."
archsynth admin serve --host 0.0.0.0 --port 8000
```

---

## 5. Engineering Controls, 12-Factor & Shift-Left Security

### 12-Factor Compliance Matrix
| Factor | Implementation |
| :--- | :--- |
| **I–II. Codebase & Dependencies** | Single monorepo with pinned `backend/pyproject.toml` and `frontend/package-lock.json`. |
| **III. Config** | 100% env-driven via `pydantic-settings` (`ARCHSYNTH_*`), production fails fast on missing JWT/Fernet keys. |
| **IV. Backing Services** | SQLite ↔ PostgreSQL (`DATABASE_URL`), LLM APIs, and NVIDIA Auto Ontology attached purely via config. |
| **V–IX. Build/Run/Stateless/Disposable** | Multi-stage non-root `Dockerfile`s, stateless Uvicorn workers, `/health/live` & `/health/ready` probes. |
| **XI–XII. Logs & Admin** | `structlog` JSON logs to stdout with automatic secret redaction; `archsynth admin migrate|seed-admin`. |

### Shift-Left Security, Pen-Testing & >=90% Coverage Gates
| Control | Tooling | Command / Enforcement |
| :--- | :--- | :--- |
| **Backend Coverage (>=90% Branch+Line)** | `pytest` + `pytest-cov` | `make test-backend` (enforced `--cov-fail-under=90`) |
| **Frontend Coverage (>=90% Stmts/Funcs/Lines)** | `vitest` + `@vitest/coverage-v8` | `make test-frontend` |
| **Lint & Static Typing** | `ruff` (incl. `S`, `B`, `C90`), `mypy --strict`, `eslint` + `eslint-plugin-security`, `tsc --noEmit` | `make lint` |
| **SAST** | `bandit` + Semgrep (`security/.semgrep.yml`) | `make sast` + CI Semgrep job |
| **SCA (CVE Audits)** | `pip-audit` + `npm audit --audit-level=high` | `make sca` |
| **Secret Scanning** | `detect-secrets` + `.pre-commit-config.yaml` | `make secrets` |
| **Automated API Pen-Test & Fuzzing** | `schemathesis` OpenAPI fuzzing + `tests/security/` (RBAC, JWT `alg=none`, SSRF, path traversal, upload abuse, XXE via `defusedxml`) | `make fuzz` |
| **DAST** | OWASP ZAP Automation Framework (`security/zap/zap-baseline.yaml`) | `make dast-zap` + CI ZAP job |
| **Docs-as-Code Drift Gate** | Archify IR schema + file evidence verification + diff check | `make docs-check` + CI |

---

## 6. Architecture Decision Records (ADRs)

{chr(10).join(adr_blocks)}

---

## 7. Docs-as-Code & Archify Versioning Workflow

This repository uses an **Archify-compatible Docs-as-Code** workflow so architecture diagrams, code evidence, `README.md`, and interactive `readme.html` remain cryptographically synchronized with source code:

1. **Snapshot History**: Versioned JSON IR snapshots live in `.archify/snapshots/<version>/architecture.json` and are indexed in [`.archify/versions.json`](./.archify/versions.json).
2. **Optional Archify Agent Skill**: You can also install the Archify skill (`npx skills add tt-a1i/archify -g`) to author additional sequence/dataflow/PR-diff views directly into `.archify/`.
3. **Compile & Verify**:
   ```bash
   make docs         # Validate IR + file evidence, update checksums, compile README.md & readme.html
   make docs-check   # CI drift gate (fails if any file evidence is missing or docs are out of sync)
   python scripts/docs_build.py --diff v0.1.0 v0.2.0  # Before / Delta / After architectural diff
   ```

### Version Ledger

| Version | Date | Snapshot Path | SHA-256 (prefix) | Summary |
| :--- | :--- | :--- | :--- | :--- |
{chr(10).join(version_rows)}

---

## 8. How to Run ArchSynth

### Prerequisites
- **Python 3.9–3.13** (for backend API, services, and `archsynth` CLI)
- **Node.js 20+ & npm** (for the React TypeScript UI)
- **Optional:** Docker & Docker Compose (for containerized PostgreSQL, `pgvector` / NVIDIA Auto Ontology overlay, and OWASP ZAP DAST)

---

### Option A: Run Locally (Windows, macOS & Linux — FastAPI Backend + React UI)

#### Quick Cross-Platform One-Command Install (Windows, macOS, or Linux)
```bash
# Works identically on Windows (PowerShell / cmd), macOS, and Linux (no Make required):
python scripts/install.py
# Or on Windows PowerShell natively:
.\\scripts\\install.ps1
```
- Creates `.env` from `.env.example`, sets up `backend/.venv`, installs backend + frontend dependencies, runs `archsynth admin migrate`, and enables the local Git pre-commit gatekeeper hook.
- Supports corporate PyPI mirrors via `--pip-index-url` / `--pip-trusted-host` (or `PIP_INDEX_URL` / `PIP_TRUSTED_HOST`).

#### Start Locally on Windows (PowerShell)
```powershell
# Launch both FastAPI backend (port 8000) and React UI (port 5173):
.\\scripts\\dev.ps1

# Or run separately in two PowerShell terminals:
# Terminal 1 (Backend):
cd backend; .\\.venv\\Scripts\\uvicorn.exe archsynth.main:app --reload --port 8000
# Terminal 2 (Frontend):
cd frontend; npm run dev
```

#### Start Locally on macOS / Linux (Makefile)
1. **Configure Environment (12-Factor):**
   ```bash
   cp .env.example .env
   # Optional: set OPENAI_API_KEY / ANTHROPIC_API_KEY / GEMINI_API_KEY or AUTO_ONTOLOGY_BASE_URL.
   # Out of the box, the offline `mock` LLM and `native_graph` ontology work with zero API keys.
   ```

2. **Install & Initialize Backend (Terminal 1):**
   ```bash
   # Uses public PyPI (https://pypi.org/simple) by default:
   make install-backend

   # Or override with an enterprise PyPI proxy / Artifactory mirror:
   PIP_INDEX_URL=https://artifactory.example.com/api/pypi/simple make install-backend
   # Optional self-signed proxy host:
   PIP_INDEX_URL=https://pypi.corp.local/simple PIP_TRUSTED_HOST=pypi.corp.local make install-backend

   backend/.venv/bin/archsynth admin migrate
   # Optional: bootstrap an admin user
   backend/.venv/bin/archsynth admin seed-admin --email admin@archsynth.local --password "ChangeMe123!"
   make dev-backend
   ```
   - Backend API: `http://127.0.0.1:8000`
   - Interactive OpenAPI / Swagger UI: `http://127.0.0.1:8000/docs`
   - Health Probes: `http://127.0.0.1:8000/health/live` and `http://127.0.0.1:8000/health/ready`

3. **Install & Start React Frontend (Terminal 2):**
   ```bash
   make install-frontend
   make dev-frontend
   ```
   - React UI: `http://localhost:5173` (Vite automatically proxies `/api` and `/health` to `http://127.0.0.1:8000`).

4. **First-Time UI Workflow:**
   - Open `http://localhost:5173`, click **Register**, create an `Architect` account, or use the dev **Fill Super User** / **Fill Architect** buttons on the Sign In screen.
   - Click **Create Project** and select your output target (`FINOS CALM`, `C4 Model`, `Structurizr`, or `Ontology JSON-LD`) and serialization (`JSON` or `YAML`).
   - Open the project workspace to use **Chat** (Conversational UI), **Sources** (GitHub/GitLab/Confluence/Local Folder/Word `.docx`/Diagrams), **Ontology** (Discover, Certify, & Evaluation Benchmarks), **Config**, and **Synthesize** (preview & download validated specs).

---

### Configuring API Keys (UI vs. `.env`)

ArchSynth supports **two ways** to configure API keys and tokens — per-project in the UI (encrypted at rest) or globally via `.env` environment variables:

1. **Option 1 — In the Web UI (Per Project, Encrypted at Rest):**
   - Open a project → **Config** (or during **Create Project**) → expand **LLM Provider Settings** (or **4-Gate LLM Guardrails** / **Ontology Engine Settings** / **Monitoring Settings**).
   - Select your provider (`OpenAI`, `Anthropic Claude`, `Google Gemini`, `Ollama`, external guardrails adapter, etc.), paste your key into the `Api Key` / `Api Token` field, and click **Save Project Configuration**.
   - Keys are encrypted at rest with Fernet (`ARCHSYNTH_SECRET_ENCRYPTION_KEY`) and returned masked (`********`) by the API. Leaving a masked field unchanged preserves the stored secret.

2. **Option 2 — Via `.env` Environment Variables (Shared Fallback):**
   - Copy `.env.example` to `.env` in the repository root, fill in the keys you need, and restart the backend (`make dev-backend`). Any project with an empty `api_key` field automatically falls back to the matching environment variable:

| Integration | Environment Variable(s) | Notes |
|---|---|---|
| **OpenAI** | `OPENAI_API_KEY` | Also supports OpenAI-compatible `base_url` in project config. |
| **Anthropic Claude** | `ANTHROPIC_API_KEY` | Supports multimodal diagram vision. |
| **Google Gemini** | `GEMINI_API_KEY` | Defaults to `gemini-2.5-flash`. |
| **Ollama (Local)** | `OLLAMA_BASE_URL=http://localhost:11434` | No API key required. |
| **Programmable Guardrails Server** | `NEMO_GUARDRAILS_BASE_URL`, `NEMO_GUARDRAILS_API_TOKEN` | Optional; falls back to native 4-gate guardrails when unset. |
| **Safety Classifier Guardrails** | `LLAMA_GUARD_ENDPOINT_URL`, `LLAMA_GUARD_API_KEY` | Works with local or OpenAI-compatible safety endpoints. |
| **External Auto-Ontology Service** | `AUTO_ONTOLOGY_BASE_URL`, `AUTO_ONTOLOGY_API_TOKEN` | Optional remote catalog sync. |
| **Remote LLM Observability** | `ARCHSYNTH_LANGFUSE_HOST`, `ARCHSYNTH_LANGFUSE_PUBLIC_KEY`, `ARCHSYNTH_LANGFUSE_SECRET_KEY` | Optional LLM tracing & cost monitoring. |
| **LDAP / OIDC Directories** | `ARCHSYNTH_LDAP_SERVER_URL`, `ARCHSYNTH_LDAP_BASE_DN`, `ARCHSYNTH_OIDC_ISSUER_URL` | Enterprise RBAC group-to-role mapping. |

---

### Option B: Run via CLI (`archsynth`)

```bash
source backend/.venv/bin/activate

# 1. Initialize local SQLite database
archsynth admin migrate

# 2. Create a project (offline local mode — no server required)
archsynth project create --name "Payments Platform" --target calm --format yaml \\
  --llm mock --ontology-engine nvidia_auto_ontology --eval-engine nvidia_auto_ontology_eval

# 3. Attach sources & capture conversational context (use project_id from step 2)
archsynth source add <project_id> --plugin local_folder --label "Workspace" --config '{{"path": "."}}'
archsynth chat send <project_id> -m "Customer calls Payment API which persists in Ledger Database with JWT RBAC"

# 4. Build & validate semantic ontology + run evaluation benchmarks
archsynth ontology discover <project_id> --engine nvidia_auto_ontology
archsynth ontology validate <project_id>
archsynth eval benchmark <project_id> --engine nvidia_auto_ontology_eval

# 5. Synthesize schema-validated output to disk
archsynth synthesize <project_id> --target calm --format yaml --out architecture.yaml

# Remote API mode (targets a running FastAPI server with JWT):
archsynth --api-url http://127.0.0.1:8000 --token <JWT> project list
```

---

### Option C: Run with Docker Compose (PostgreSQL + Optional `pgvector` Overlay)

```bash
# Standard full stack (Backend + React/Nginx Frontend + PostgreSQL 16)
docker compose up --build

# With pgvector ontology overlay
docker compose -f docker-compose.yml -f docker-compose.nvidia.yml up --build

# With self-hosted observability dashboard (http://localhost:3000)
docker compose -f docker-compose.yml -f docker-compose.langfuse.yml up --build

# Run OWASP ZAP DAST security scan against the containerized backend
make dast-zap
```

---

### Running Tests, >=90% Coverage, Security & Docs Verification

```bash
make lint           # Ruff (incl. Bandit S), Mypy --strict, ESLint + eslint-plugin-security, tsc
make sast           # Bandit SAST scan
make test-backend   # Pytest unit, integration, CLI, security & Schemathesis fuzzing (>=90% cov)
make test-frontend  # Vitest + React Testing Library (>=90% cov)
make sca            # pip-audit & npm audit
make secrets        # detect-secrets scan
make docs-check     # Verify Archify IR, code evidence paths, README.md & readme.html
```
"""


def render_readme_html(
    ir: Dict[str, Any],
    versions: Dict[str, Any],
    digest: str,
    plugins: Dict[str, List[Dict[str, Any]]],
    endpoints: List[Dict[str, str]],
) -> str:
    """Compile a self-contained, zero-CDN interactive Docs-as-Code HTML portal with Archify explorer."""
    total_plugins = sum(len(v) for v in plugins.values())
    ir_json_safe = json.dumps(ir).replace("</", "<\\/")
    token_data_safe = json.dumps(
        {"stages": LIFE_OF_A_TOKEN_STAGES, "layers": LIFE_OF_A_TOKEN_LAYERS}
    ).replace("</", "<\\/")

    plugin_rows_html = []
    for cat, items in plugins.items():
        for item in items:
            keys = list((item.get("config_schema", {}).get("properties") or {}).keys())
            keys_html = ", ".join(f"<code>{html.escape(k)}</code>" for k in keys[:5]) or "<em>none</em>"
            plugin_rows_html.append(
                f"<tr><td><span class='pill'>{html.escape(cat)}</span></td>"
                f"<td><code>{html.escape(item['name'])}</code></td>"
                f"<td>{html.escape(item['display_name'])}</td>"
                f"<td>{html.escape(item['description'])}</td>"
                f"<td>{keys_html}</td></tr>"
            )

    endpoint_rows_html = [
        f"<tr><td><span class='method m-{ep['method'].lower()}'>{html.escape(ep['method'])}</span></td>"
        f"<td><code>{html.escape(ep['path'])}</code></td>"
        f"<td>{html.escape(ep['tag'])}</td>"
        f"<td>{html.escape(ep['summary'])}</td></tr>"
        for ep in endpoints
    ]

    adr_cards_html = [
        f"<article class='card adr-card'>"
        f"<div class='row-between'><h4>{html.escape(a['id'])}: {html.escape(a['title'])}</h4>"
        f"<span class='pill pill-ok'>{html.escape(a['status'])}</span></div>"
        f"<p><strong>Decision:</strong> {html.escape(a['decision'])}</p>"
        f"<p class='muted'><strong>Rationale:</strong> {html.escape(a['rationale'])}</p></article>"
        for a in ir["adrs"]
    ]

    version_rows_html = [
        f"<tr><td><code>{html.escape(v['version'])}</code></td>"
        f"<td>{html.escape(v['date'])}</td>"
        f"<td><code>{html.escape(v['snapshotPath'])}</code></td>"
        f"<td><code>{html.escape((v.get('sha256') or digest)[:16])}</code></td>"
        f"<td>{html.escape(v['summary'])}</td></tr>"
        for v in versions["versions"]
    ]

    return f"""<!doctype html>
<html lang="en" data-theme="dark">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html.escape(ir['project']['name'])} — Technical Docs &amp; Archify Explorer ({html.escape(ir['version'])})</title>
  <style>
    :root {{
      --bg: #0b1120; --surface: #111827; --surface-2: #1e293b; --border: #273549;
      --text: #f1f5f9; --muted: #94a3b8; --accent: #38bdf8; --ok: #22c55e; --warn: #fbbf24;
    }}
    html[data-theme="light"] {{
      --bg: #f8fafc; --surface: #ffffff; --surface-2: #f1f5f9; --border: #cbd5e1;
      --text: #0f172a; --muted: #475569; --accent: #0284c7; --ok: #15803d; --warn: #b45309;
    }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; font-family: Inter, ui-sans-serif, system-ui, -apple-system, sans-serif; background: var(--bg); color: var(--text); line-height: 1.55; }}
    .layout {{ display: grid; grid-template-columns: 260px 1fr; min-height: 100vh; }}
    aside {{ position: sticky; top: 0; height: 100vh; overflow-y: auto; background: var(--surface); border-right: 1px solid var(--border); padding: 1.25rem; }}
    main {{ padding: 2rem 2.5rem 4rem; max-width: 1220px; width: 100%; }}
    h1, h2, h3, h4 {{ margin-top: 0; letter-spacing: -0.015em; }}
    h2 {{ margin-top: 2.5rem; padding-bottom: 0.4rem; border-bottom: 1px solid var(--border); }}
    nav a {{ display: block; padding: 0.42rem 0.6rem; color: var(--muted); text-decoration: none; border-radius: 6px; font-size: 0.92rem; }}
    nav a:hover {{ background: var(--surface-2); color: var(--text); }}
    .badge-row {{ display: flex; flex-wrap: wrap; gap: 0.5rem; margin: 0.75rem 0 1.25rem; }}
    .pill {{ display: inline-block; padding: 0.18rem 0.55rem; border-radius: 999px; font-size: 0.76rem; background: var(--surface-2); border: 1px solid var(--border); }}
    .pill-ok {{ color: var(--ok); border-color: var(--ok); }}
    .card {{ background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 1.15rem; margin-bottom: 1rem; }}
    .row-between {{ display: flex; justify-content: space-between; align-items: center; gap: 0.75rem; flex-wrap: wrap; }}
    .controls {{ display: flex; gap: 0.5rem; flex-wrap: wrap; align-items: center; margin-bottom: 0.75rem; }}
    button, input {{ background: var(--surface-2); color: var(--text); border: 1px solid var(--border); border-radius: 6px; padding: 0.4rem 0.7rem; font-size: 0.85rem; }}
    button {{ cursor: pointer; font-weight: 600; }}
    button:hover {{ border-color: var(--accent); }}
    .explorer-grid {{ display: grid; grid-template-columns: 1fr 340px; gap: 1rem; align-items: start; }}
    .svg-stage {{ background: var(--bg); border: 1px solid var(--border); border-radius: 8px; overflow: auto; min-height: 620px; padding: 0.5rem; }}
    .evidence-drawer {{ background: var(--surface-2); border: 1px solid var(--border); border-radius: 8px; padding: 1rem; }}
    .evidence-item {{ background: var(--surface); border: 1px solid var(--border); border-radius: 6px; padding: 0.5rem 0.65rem; margin-top: 0.45rem; font-size: 0.82rem; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.86rem; background: var(--surface); border: 1px solid var(--border); border-radius: 8px; overflow: hidden; }}
    th, td {{ text-align: left; padding: 0.55rem 0.7rem; border-bottom: 1px solid var(--border); vertical-align: top; }}
    th {{ background: var(--surface-2); font-weight: 600; }}
    code {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.82rem; background: var(--surface-2); padding: 0.1rem 0.35rem; border-radius: 4px; }}
    pre {{ background: #020617; color: #e2e8f0; padding: 1rem; border-radius: 8px; overflow-x: auto; font-size: 0.82rem; }}
    .muted {{ color: var(--muted); font-size: 0.9rem; }}
    .method {{ font-weight: 700; font-size: 0.74rem; padding: 0.15rem 0.45rem; border-radius: 4px; }}
    .m-get {{ background: rgba(56,189,248,0.2); color: #38bdf8; }}
    .m-post {{ background: rgba(34,197,94,0.2); color: #22c55e; }}
    .m-patch {{ background: rgba(251,191,36,0.2); color: #fbbf24; }}
    .m-delete {{ background: rgba(239,68,68,0.2); color: #ef4444; }}
    svg text {{ font-family: Inter, system-ui, sans-serif; }}
    .node-box {{ cursor: pointer; transition: opacity 0.18s ease; }}
    .node-box rect.card-bg {{ fill: var(--surface); transition: stroke-width 0.15s, filter 0.15s; }}
    .node-box:hover rect.card-bg, .node-box.selected rect.card-bg {{ stroke-width: 2.5; filter: drop-shadow(0 0 8px rgba(56,189,248,0.35)); }}
    .node-title {{ fill: var(--text); font-size: 12px; font-weight: 700; }}
    .node-tech {{ fill: var(--muted); font-size: 10px; }}
    .edge-path {{ fill: none; stroke: #64748b; stroke-width: 1.5; stroke-linecap: round; stroke-linejoin: round; opacity: 0.48; transition: opacity 0.18s, stroke 0.18s, stroke-width 0.18s; }}
    .edge-path.active {{ stroke: var(--accent); stroke-width: 2.4; opacity: 1; }}
    .edge-path.dimmed-edge {{ opacity: 0.12; }}
    .edge-pill rect {{ fill: var(--surface); stroke: var(--accent); stroke-width: 1; }}
    .edge-pill text {{ fill: var(--text); font-size: 9.5px; font-weight: 600; }}
    .dimmed {{ opacity: 0.22; }}
    .token-btn.active {{ background: var(--accent); color: #0b1120; border-color: var(--accent); }}
    .token-svg-stage {{ background: var(--bg); border: 1px solid var(--border); border-radius: 10px; overflow-x: auto; padding: 0.75rem; margin-bottom: 1rem; }}
    .token-svg-stage svg {{ display: block; margin: 0 auto; max-width: 960px; width: 100%; height: auto; }}
    .token-inspector-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: 0.75rem; }}
    .token-detail-box {{ background: var(--surface-2); border: 1px solid var(--border); border-radius: 8px; padding: 0.85rem; }}
    .token-detail-box h4 {{ margin: 0 0 0.4rem; font-size: 0.92rem; }}
    .token-detail-box p {{ margin: 0 0 0.55rem; font-size: 0.86rem; color: var(--muted); }}
    .token-detail-box ul {{ margin: 0; padding-left: 1.15rem; font-size: 0.85rem; color: var(--text); }}
    .token-detail-box li {{ margin-bottom: 0.3rem; }}
    .token-chip-row {{ display: flex; flex-wrap: wrap; gap: 0.35rem; }}
    .token-chip {{ display: inline-block; padding: 0.16rem 0.5rem; border-radius: 6px; font-size: 0.76rem; background: var(--surface); border: 1px solid var(--border); color: var(--text); }}
    .token-stage-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(310px, 1fr)); gap: 0.85rem; margin-top: 0.85rem; }}
    .token-stage-card {{ background: var(--surface-2); border: 1px solid var(--border); border-radius: 8px; padding: 0.95rem; }}
    .token-stage-card h4 {{ margin: 0; font-size: 0.96rem; }}
    .token-stage-card p {{ font-size: 0.88rem; margin: 0.45rem 0; }}
    .token-stage-card ul {{ margin: 0.35rem 0 0.55rem; padding-left: 1.15rem; font-size: 0.85rem; color: var(--muted); }}
    .token-stage-card li {{ margin-bottom: 0.25rem; }}
    .token-lane {{ cursor: pointer; }}
    .token-lane:focus {{ outline: none; }}
    @media (max-width: 980px) {{
      .layout {{ grid-template-columns: 1fr; }}
      aside {{ position: static; height: auto; border-right: none; border-bottom: 1px solid var(--border); }}
      .explorer-grid {{ grid-template-columns: 1fr; }}
    }}
  </style>
</head>
<body>
  <div class="layout">
    <aside>
      <h3>ArchSynth Docs</h3>
      <p class="muted">Docs-as-Code · {html.escape(ir['version'])}</p>
      <div class="controls">
        <button id="themeToggle" type="button">Toggle Light/Dark</button>
      </div>
      <nav>
        <a href="#run">0. How to Run</a>
        <a href="#archify-explorer">1. Interactive Architecture (Archify IR)</a>
        <a href="#life-of-a-token">2. Life of a Token (Interactive)</a>
        <a href="#plugins">3. Plug-and-Play Plugins ({total_plugins})</a>
        <a href="#ontology">4. Ontology &amp; Eval Modules</a>
        <a href="#api">5. REST API Matrix ({len(endpoints)})</a>
        <a href="#cli">6. CLI Reference</a>
        <a href="#security">7. 12-Factor &amp; Shift-Left Security</a>
        <a href="#adrs">8. Architecture Decision Records</a>
        <a href="#versioning">9. Archify Version Ledger</a>
      </nav>
    </aside>

    <main>
      <header>
        <h1>{html.escape(ir['project']['name'])}</h1>
        <p class="muted">{html.escape(ir['project']['summary'])}</p>
        <div class="badge-row">
          <span class="pill pill-ok">Archify IR {html.escape(ir['version'])} Verified</span>
          <span class="pill">SHA-256: <code>{digest[:16]}</code></span>
          <span class="pill">{len(ir['nodes'])} Verified Nodes · {len(ir['edges'])} Edges</span>
          <span class="pill">{total_plugins} Plugins · {len(endpoints)} API Endpoints</span>
          <span class="pill pill-ok">Coverage Gate &ge; 90%</span>
        </div>
      </header>

      <section id="run">
        <h2>0. How to Run ArchSynth</h2>
        <div class="card">
          <h4>Option A — Local Development (FastAPI Backend + React UI)</h4>
          <p class="muted">Requires Python 3.9–3.13 and Node.js 20+. Works out-of-the-box with SQLite and the offline <code>mock</code> LLM provider (no external API keys needed).</p>
          <pre># 1. Configure 12-Factor environment
cp .env.example .env

# 2. Terminal 1 — Install backend (defaults to https://pypi.org/simple; override via PIP_INDEX_URL)
make install-backend
# Corporate proxy example: PIP_INDEX_URL=https://artifactory.corp.local/api/pypi/simple make install-backend
backend/.venv/bin/archsynth admin migrate
make dev-backend

# 3. Terminal 2 — Install &amp; start React UI (http://localhost:5173)
make install-frontend
make dev-frontend</pre>
        </div>
        <div class="card">
          <h4>Option B — CLI Only (Offline Local or Remote API)</h4>
          <pre>source backend/.venv/bin/activate
archsynth admin migrate
archsynth project create --name "Payments Platform" --target calm --format yaml --ontology-engine nvidia_auto_ontology
archsynth source add &lt;project_id&gt; --plugin local_folder --label "Workspace" --config '{{"path": "."}}'
archsynth chat send &lt;project_id&gt; -m "Customer calls Payment API which persists in Ledger Database with JWT RBAC"
archsynth ontology discover &lt;project_id&gt; --engine nvidia_auto_ontology
archsynth eval benchmark &lt;project_id&gt; --engine nvidia_auto_ontology_eval
archsynth synthesize &lt;project_id&gt; --target calm --format yaml --out architecture.yaml</pre>
        </div>
        <div class="card">
          <h4>Option C — Docker Compose (PostgreSQL, Optional pgvector &amp; OWASP ZAP DAST)</h4>
          <pre>docker compose up --build                                                     # Full stack + PostgreSQL
docker compose -f docker-compose.yml -f docker-compose.nvidia.yml up --build  # With pgvector overlay
make dast-zap                                                                 # OWASP ZAP DAST scan
make lint &amp;&amp; make sast &amp;&amp; make test-backend &amp;&amp; make test-frontend &amp;&amp; make docs-check</pre>
        </div>
      </section>

      <section id="archify-explorer">
        <h2>1. Interactive Architecture Explorer (Compiled from Archify JSON IR)</h2>
        <div class="card">
          <div class="controls">
            <input id="nodeSearch" type="search" placeholder="Search nodes, tech, or files..." />
            <button id="zoomOut" type="button">Zoom -</button>
            <button id="zoomReset" type="button">100%</button>
            <button id="zoomIn" type="button">Zoom +</button>
            <button id="toggleLabels" type="button">Show All Edge Labels</button>
            <button id="clearSelection" type="button">Reset Focus</button>
            <span class="muted">Click any node to spotlight its connections &amp; verified code evidence.</span>
          </div>
          <div class="explorer-grid">
            <div class="svg-stage">
              <svg id="archSvg" width="940" height="860" viewBox="0 0 940 860" role="img" aria-label="ArchSynth Verified Architecture Diagram"></svg>
            </div>
            <div id="evidenceDrawer" class="evidence-drawer">
              <h4>Code Evidence Inspector</h4>
              <p class="muted">Select a component node in the diagram to view its verified repository paths, protocols, and security controls.</p>
            </div>
          </div>
        </div>
      </section>

      <section id="life-of-a-token">
        <h2>2. Life of a Token (Interactive Pipeline Walkthrough)</h2>
        <div class="card">
          <div class="row-between">
            <div>
              <h3>How the Parser Adapts by Project Type &amp; Layer</h3>
              <p class="muted" style="margin: 0.2rem 0 0.75rem;">
                Select any layer below or click a lane directly inside the diagram to inspect how its
                inputs, deterministic static bypass, language model synthesis, and drift reconciliation
                come together.
              </p>
            </div>
            <div class="badge-row" style="margin: 0;">
              <span id="tokenBaitsBadge" class="pill"></span>
              <span id="tokenCompressionBadge" class="pill pill-ok"></span>
            </div>
          </div>
          <div id="tokenLayerButtons" class="controls" role="group" aria-label="Project layer parser guide"></div>
          <div class="token-svg-stage">
            <svg id="tokenFlowSvg" viewBox="0 0 960 880" role="img" aria-label="Interactive Life of a Token Parallel Pipeline"></svg>
          </div>
          <div id="tokenLayerInspector" class="token-inspector-grid"></div>
        </div>

        <div class="card">
          <div class="row-between">
            <div>
              <h3>End-to-End Stage Walkthrough</h3>
              <p class="muted" style="margin: 0.2rem 0 0.75rem;">
                Filter the six stages from project onboarding to interactive workspace views and telemetry.
              </p>
            </div>
          </div>
          <div id="tokenStageButtons" class="controls" role="group" aria-label="Life of a Token stages"></div>
          <div id="tokenStagesContainer" class="token-stage-grid"></div>
        </div>
      </section>

      <section id="plugins">
        <h2>3. Plug-and-Play Plugin Registry ({total_plugins} Built-in + Entry Points)</h2>
        <p class="muted">Exported live from <code>archsynth.plugins.registry.build_default_registry()</code>. Every plugin exports a Pydantic JSON Schema consumed dynamically by React and CLI.</p>
        <div class="controls">
          <input id="pluginFilter" type="search" placeholder="Filter plugins by category, name, or description..." />
        </div>
        <table id="pluginTable">
          <thead><tr><th>Category</th><th>ID</th><th>Display Name</th><th>Description</th><th>Config Keys</th></tr></thead>
          <tbody>{''.join(plugin_rows_html)}</tbody>
        </table>
      </section>

      <section id="ontology">
        <h2>4. Semantic Architecture Ontology &amp; Evaluation Modules</h2>
        <div class="card">
          <h3>4-Stage Hybrid Parsing &amp; Reconciliation Pipeline</h3>
          <ol>
            <li><strong>Deterministic Ground Truth (Code, Manifests, CFG &amp; Two-Track Docs):</strong> Parses monorepo/multi-repo hierarchy (<code>Containers &amp; Services &rarr; Components &amp; Modules &rarr; APIs &amp; Interfaces</code>), extracts a verified <code>FactManifest</code> (dependencies, SDKs, IaC, <code>file:line</code> tags), builds intra-procedural <strong>Control Flow Graphs (CFGs)</strong> with cyclomatic complexity &amp; I/O-in-loop warnings, and splits docs into <em>Track A Hard Contracts</em> (OpenAPI, AsyncAPI, Protobuf, GraphQL, embedded Mermaid) vs. <em>Track B Prose/ADRs</em> (heading chunks, ADR decisions, staleness detection).</li>
            <li><strong>Bidirectional Map-Reduce LLM Synthesis:</strong> Anchors LLM passes with ADR/README priors + <code>FactManifest</code> + compressed AST stubs to emit dual-provenance (<code>code_evidence</code> + <code>doc_evidence</code>) entities.</li>
            <li><strong>Cross-Layer Stitching &amp; Verification Guardrails:</strong> Matches outbound Frontend HTTP calls to Backend route handlers and downgrades unverified LLM claims not backed by <code>verified_files</code>.</li>
            <li><strong>Architecture Drift &amp; On-Demand Deep Dive:</strong> Surfaces <em>Confirmed</em>, <em>Shadow Architecture (Code Only)</em>, and <em>Documentation Drift (Docs Only)</em>, plus on-demand <code>/cfg</code> and <code>/deep-dive</code> module inspection.</li>
          </ol>
        </div>
        <div class="card">
          <h3>5-Stage Lifecycle: Discover &rarr; Ground &rarr; Validate &rarr; Expose &rarr; Learn</h3>
          <p>All 7 connectors produce normalized <code>IngestedArtifact</code> objects parsed by deterministic static analyzers (Python AST, FastAPI routes, SQL DDL, <code>docker-compose.yml</code>, Word <code>.docx</code>, Confluence HTML, <code>defusedxml</code> SVG) and optional multimodal LLMs into <code>ArchitectureOntology</code>.</p>
          <ul>
            <li><strong>External Auto-Ontology (<code>nvidia_auto_ontology</code>):</strong> Connects to an external auto-ontology service via SSRF-safe HTTP (<code>check_readiness</code>, <code>ingestion/compile</code>, <code>terms/search</code>, <code>questions/check-answerable</code>, <code>questions/ask</code>) + optional SDK detection + <code>pgvector</code> overlay.</li>
            <li><strong>Ontology Evaluation Suite (<code>nvidia_auto_ontology_eval</code>):</strong> Dual-arm comparative benchmark (Control vs. Ontology-Grounded Treatment), Retrieval evaluation (Precision@K, Recall@K, MRR), and standalone CSV/JSON Judge re-scorer.</li>
          </ul>
        </div>
      </section>

      <section id="api">
        <h2>5. FastAPI v1 REST API Matrix ({len(endpoints)} Endpoints)</h2>
        <table>
          <thead><tr><th>Method</th><th>Path</th><th>Tag</th><th>Operation</th></tr></thead>
          <tbody>{''.join(endpoint_rows_html)}</tbody>
        </table>
      </section>

      <section id="cli">
        <h2>6. First-Class <code>archsynth</code> CLI (Offline Local &amp; Remote API Modes)</h2>
        <pre>archsynth plugins list
archsynth project create --name "Payments Platform" --target calm --format yaml --ontology-engine nvidia_auto_ontology
archsynth source add &lt;project_id&gt; --plugin local_folder --label "Repo" --config '{{"path": "."}}'
archsynth chat send &lt;project_id&gt; -m "Customer calls Payment API which persists in Ledger Database with JWT RBAC"
archsynth ontology discover &lt;project_id&gt; --engine nvidia_auto_ontology
archsynth eval benchmark &lt;project_id&gt; --engine nvidia_auto_ontology_eval
archsynth eval judge-csv ./eval_results.csv
archsynth synthesize &lt;project_id&gt; --target calm --format yaml --out architecture.yaml</pre>
      </section>

      <section id="security">
        <h2>7. 12-Factor Architecture &amp; Shift-Left Security Controls</h2>
        <table>
          <thead><tr><th>Domain</th><th>Controls &amp; Libraries</th><th>Verification Gate</th></tr></thead>
          <tbody>
            <tr><td><strong>Auth &amp; Crypto</strong></td><td>Scrypt password KDF, strict JWT (rejects <code>alg=none</code>), RBAC (<code>admin/architect/viewer</code>), Fernet secret encryption at rest, automatic log/API secret redaction</td><td><code>tests/security/</code> + <code>pytest</code></td></tr>
            <tr><td><strong>Injection &amp; Perimeter</strong></td><td>SSRF IP/scheme blocker (<code>SafeHttpClient</code>), allowed-root path confinement, upload extension/size limits, <code>defusedxml</code> XXE defense, CSP/X-Frame/nosniff headers</td><td><code>bandit</code>, Semgrep, <code>tests/security/</code></td></tr>
            <tr><td><strong>Quality &amp; Coverage</strong></td><td>Ruff (incl. <code>S</code>, <code>B</code>, <code>C90</code>), <code>mypy --strict</code>, ESLint + <code>eslint-plugin-security</code>, <code>tsc --noEmit</code></td><td>&ge; 90% enforced backend &amp; frontend</td></tr>
            <tr><td><strong>SCA, Secrets &amp; DAST</strong></td><td><code>pip-audit</code>, <code>npm audit</code>, <code>detect-secrets</code>, <code>schemathesis</code> OpenAPI fuzzing, OWASP ZAP Automation (<code>security/zap/zap-baseline.yaml</code>)</td><td><code>make sca secrets fuzz dast-zap</code> + CI</td></tr>
          </tbody>
        </table>
      </section>

      <section id="adrs">
        <h2>8. Architecture Decision Records (ADRs)</h2>
        {''.join(adr_cards_html)}
      </section>

      <section id="versioning">
        <h2>9. Archify Docs-as-Code Version Ledger</h2>
        <p class="muted">Regenerate with <code>make docs</code>, verify CI drift with <code>make docs-check</code>, and compare snapshots via <code>python scripts/docs_build.py --diff v0.1.0 v0.2.0</code>.</p>
        <table>
          <thead><tr><th>Version</th><th>Date</th><th>Snapshot IR</th><th>SHA-256</th><th>Summary</th></tr></thead>
          <tbody>{''.join(version_rows_html)}</tbody>
        </table>
      </section>
    </main>
  </div>

  <script>
    const ARCHIFY_IR = {ir_json_safe};
    let zoom = 1;
    let selectedNodeId = null;
    let showAllLabels = false;

    function wrapText(text, maxChars) {{
      const words = text.split(/\\s+/);
      const lines = [];
      let current = "";
      for (const word of words) {{
        if ((current + " " + word).trim().length <= maxChars) {{
          current = (current + " " + word).trim();
        }} else {{
          if (current) lines.push(current);
          current = word;
        }}
      }}
      if (current) lines.push(current);
      return lines.slice(0, 2);
    }}

    function buildRoundedOrthogonalPath(pts, radius = 10) {{
      if (pts.length < 2) return "";
      let d = `M ${{pts[0][0]}} ${{pts[0][1]}}`;
      for (let i = 1; i < pts.length - 1; i++) {{
        const [x0, y0] = pts[i - 1];
        const [x1, y1] = pts[i];
        const [x2, y2] = pts[i + 1];
        const dx1 = x1 - x0, dy1 = y1 - y0;
        const dx2 = x2 - x1, dy2 = y2 - y1;
        const len1 = Math.hypot(dx1, dy1) || 1;
        const len2 = Math.hypot(dx2, dy2) || 1;
        const r = Math.min(radius, len1 / 2, len2 / 2);
        const ax = x1 - (dx1 / len1) * r;
        const ay = y1 - (dy1 / len1) * r;
        const bx = x1 + (dx2 / len2) * r;
        const by = y1 + (dy2 / len2) * r;
        d += ` L ${{ax.toFixed(1)}} ${{ay.toFixed(1)}} Q ${{x1.toFixed(1)}} ${{y1.toFixed(1)}} ${{bx.toFixed(1)}} ${{by.toFixed(1)}}`;
      }}
      const last = pts[pts.length - 1];
      d += ` L ${{last[0].toFixed(1)}} ${{last[1].toFixed(1)}}`;
      return d;
    }}

    function renderDiagram(filterText = "") {{
      const svg = document.getElementById("archSvg");
      const ns = "http://www.w3.org/2000/svg";
      svg.innerHTML = "";

      const boundaries = [...ARCHIFY_IR.boundaries].sort((a, b) => a.layer - b.layer);
      const layerIndexByBoundary = {{}};
      boundaries.forEach((b, idx) => {{ layerIndexByBoundary[b.id] = idx; }});

      const leftGutter = 58;
      const rightGutter = 58;
      const bandWidth = 824;
      const canvasW = leftGutter + bandWidth + rightGutter;
      const bandH = 128;
      const bandGap = 46;
      const topMargin = 20;
      const totalH = topMargin + boundaries.length * bandH + (boundaries.length - 1) * bandGap + 28;

      svg.setAttribute("viewBox", `0 0 ${{canvasW}} ${{totalH}}`);
      svg.setAttribute("width", String(Math.round(canvasW * zoom)));
      svg.setAttribute("height", String(Math.round(totalH * zoom)));

      // Arrow markers (default muted + active accent)
      const defs = document.createElementNS(ns, "defs");
      [["arrow-muted", "#64748b"], ["arrow-active", "#38bdf8"]].forEach(([id, color]) => {{
        const marker = document.createElementNS(ns, "marker");
        marker.setAttribute("id", id);
        marker.setAttribute("viewBox", "0 0 10 10");
        marker.setAttribute("refX", "8.5");
        marker.setAttribute("refY", "5");
        marker.setAttribute("markerWidth", "6.5");
        marker.setAttribute("markerHeight", "6.5");
        marker.setAttribute("orient", "auto");
        const p = document.createElementNS(ns, "path");
        p.setAttribute("d", "M 0 1.2 L 9 5 L 0 8.8 z");
        p.setAttribute("fill", color);
        marker.appendChild(p);
        defs.appendChild(marker);
      }});
      svg.appendChild(defs);

      // Strict z-order SVG groups so edges NEVER paint over node cards or text
      const boundaryGroup = document.createElementNS(ns, "g");
      const edgeGroup = document.createElementNS(ns, "g");
      const activeEdgeGroup = document.createElementNS(ns, "g");
      const nodeGroup = document.createElementNS(ns, "g");
      const labelGroup = document.createElementNS(ns, "g");
      svg.append(boundaryGroup, edgeGroup, activeEdgeGroup, nodeGroup, labelGroup);

      // 1. Compute deterministic node geometry
      const pos = {{}};
      boundaries.forEach((b, idx) => {{
        const y = topMargin + idx * (bandH + bandGap);
        const rect = document.createElementNS(ns, "rect");
        rect.setAttribute("x", String(leftGutter));
        rect.setAttribute("y", String(y));
        rect.setAttribute("width", String(bandWidth));
        rect.setAttribute("height", String(bandH));
        rect.setAttribute("rx", "12");
        rect.setAttribute("fill", "rgba(100,116,139,0.08)");
        rect.setAttribute("stroke", b.color);
        rect.setAttribute("stroke-opacity", "0.55");
        rect.setAttribute("stroke-dasharray", "6,4");
        boundaryGroup.appendChild(rect);

        const title = document.createElementNS(ns, "text");
        title.setAttribute("x", String(leftGutter + 14));
        title.setAttribute("y", String(y + 20));
        title.setAttribute("fill", b.color);
        title.setAttribute("font-size", "11.5");
        title.setAttribute("font-weight", "700");
        title.textContent = b.label;
        boundaryGroup.appendChild(title);

        const layerNodes = ARCHIFY_IR.nodes.filter((n) => n.boundary === b.id);
        const nodeGap = 38;
        const innerPad = 18;
        const boxW = Math.floor((bandWidth - innerPad * 2 - nodeGap * (layerNodes.length - 1)) / Math.max(layerNodes.length, 1));
        const boxH = 84;
        const ny = y + 32;

        layerNodes.forEach((node, nIdx) => {{
          const nx = leftGutter + innerPad + nIdx * (boxW + nodeGap);
          pos[node.id] = {{
            x: nx,
            y: ny,
            w: boxW,
            h: boxH,
            cx: nx + boxW / 2,
            cy: ny + boxH / 2,
            left: nx,
            right: nx + boxW,
            top: ny,
            bottom: ny + boxH,
            layer: idx,
            col: nIdx,
            bandTop: y,
            bandBottom: y + bandH,
            color: b.color,
          }};
        }});
      }});

      // 2. Distribute exit/entry ports along node edges sorted by opposite X to minimize crossings
      const outPorts = {{}};
      const inPorts = {{}};
      ARCHIFY_IR.edges.forEach((e) => {{
        const a = pos[e.from], b = pos[e.to];
        if (!a || !b || a.layer === b.layer) return;
        (outPorts[e.from] = outPorts[e.from] || []).push(e);
        (inPorts[e.to] = inPorts[e.to] || []).push(e);
      }});
      Object.values(outPorts).forEach((list) => list.sort((e1, e2) => pos[e1.to].cx - pos[e2.to].cx));
      Object.values(inPorts).forEach((list) => list.sort((e1, e2) => pos[e1.from].cx - pos[e2.from].cx));

      function portX(nodeId, edge, map) {{
        const list = map[nodeId] || [edge];
        const idx = Math.max(0, list.indexOf(edge));
        const p = pos[nodeId];
        const usable = p.w * 0.64;
        const start = p.cx - usable / 2;
        return list.length === 1 ? p.cx : start + (usable * idx) / (list.length - 1);
      }}

      // Determine active neighborhood when a node is selected
      const activeEdgeIds = new Set();
      const activeNodeIds = new Set();
      if (selectedNodeId) {{
        activeNodeIds.add(selectedNodeId);
        ARCHIFY_IR.edges.forEach((e) => {{
          if (e.from === selectedNodeId || e.to === selectedNodeId) {{
            activeEdgeIds.add(e.id);
            activeNodeIds.add(e.from);
            activeNodeIds.add(e.to);
          }}
        }});
      }}

      // 3. Route every edge cleanly (horizontal, adjacent-layer Bezier, or gutter bus for skip-layer)
      let leftBusSlot = 0;
      let rightBusSlot = 0;
      const laneCounts = {{}};

      ARCHIFY_IR.edges.forEach((edge) => {{
        const a = pos[edge.from];
        const b = pos[edge.to];
        if (!a || !b) return;

        const isActive = activeEdgeIds.has(edge.id);
        const isDimmed = Boolean(selectedNodeId) && !isActive;

        let pathD = "";
        let labelX = 0;
        let labelY = 0;

        if (a.layer === b.layer) {{
          // Same-layer horizontal connection
          const goingRight = a.cx < b.cx;
          if (Math.abs(a.col - b.col) === 1) {{
            const x1 = goingRight ? a.right : a.left;
            const x2 = goingRight ? b.left - 2 : b.right + 2;
            const y = a.cy;
            pathD = `M ${{x1}} ${{y}} L ${{x2}} ${{y}}`;
            labelX = (x1 + x2) / 2;
            labelY = y - 10;
          }} else {{
            // Skip sibling in same layer: arch cleanly in the gutter below the band
            const x1 = a.cx, x2 = b.cx;
            const archY = a.bandBottom + 14;
            pathD = buildRoundedOrthogonalPath([[x1, a.bottom], [x1, archY], [x2, archY], [x2, b.bottom + 2]], 8);
            labelX = (x1 + x2) / 2;
            labelY = archY - 4;
          }}
        }} else if (Math.abs(b.layer - a.layer) === 1) {{
          // Adjacent layers: clean orthogonal stepped path inside the 46px inter-layer channel
          const goingDown = b.layer > a.layer;
          const x1 = portX(edge.from, edge, outPorts);
          const x2 = portX(edge.to, edge, inPorts);
          const y1 = goingDown ? a.bottom : a.top;
          const y2 = goingDown ? b.top - 2 : b.bottom + 2;
          const channelKey = `${{Math.min(a.layer, b.layer)}}-${{Math.max(a.layer, b.layer)}}`;
          const laneIdx = (laneCounts[channelKey] = (laneCounts[channelKey] || 0) + 1) - 1;
          const channelTop = goingDown ? a.bandBottom : b.bandBottom;
          const midY = channelTop + 11 + (laneIdx % 4) * 8;

          if (Math.abs(x1 - x2) < 6) {{
            pathD = `M ${{x1}} ${{y1}} L ${{x2}} ${{y2}}`;
            labelX = x1;
            labelY = (y1 + y2) / 2;
          }} else {{
            pathD = buildRoundedOrthogonalPath([[x1, y1], [x1, midY], [x2, midY], [x2, y2]], 9);
            labelX = (x1 + x2) / 2;
            labelY = midY;
          }}
        }} else {{
          // Multi-layer skip edge: route through dedicated left or right vertical bus gutter (never cuts across middle cards!)
          const useLeft = (a.cx + b.cx) / 2 < canvasW / 2;
          const slot = useLeft ? leftBusSlot++ : rightBusSlot++;
          const busX = useLeft ? leftGutter - 16 - slot * 14 : leftGutter + bandWidth + 16 + slot * 14;
          const x1 = portX(edge.from, edge, outPorts);
          const x2 = portX(edge.to, edge, inPorts);
          const exitY = a.bandBottom + 10 + (slot % 3) * 8;
          const enterY = b.bandTop - 10 - (slot % 3) * 8;
          pathD = buildRoundedOrthogonalPath([
            [x1, a.bottom],
            [x1, exitY],
            [busX, exitY],
            [busX, enterY],
            [x2, enterY],
            [x2, b.top - 2],
          ], 10);
          labelX = busX + (useLeft ? 54 : -54);
          labelY = (exitY + enterY) / 2;
        }}

        const pathEl = document.createElementNS(ns, "path");
        pathEl.setAttribute("d", pathD);
        pathEl.setAttribute(
          "class",
          "edge-path" + (isActive ? " active" : isDimmed ? " dimmed-edge" : "")
        );
        pathEl.setAttribute("marker-end", isActive ? "url(#arrow-active)" : "url(#arrow-muted)");
        (isActive ? activeEdgeGroup : edgeGroup).appendChild(pathEl);

        if (isActive || showAllLabels) {{
          const pillG = document.createElementNS(ns, "g");
          pillG.setAttribute("class", "edge-pill");
          const txt = edge.protocol;
          const pillW = Math.max(54, txt.length * 6.2 + 12);
          const pillH = 17;
          const pr = document.createElementNS(ns, "rect");
          pr.setAttribute("x", String(labelX - pillW / 2));
          pr.setAttribute("y", String(labelY - pillH / 2));
          pr.setAttribute("width", String(pillW));
          pr.setAttribute("height", String(pillH));
          pr.setAttribute("rx", "8");
          const pt = document.createElementNS(ns, "text");
          pt.setAttribute("x", String(labelX));
          pt.setAttribute("y", String(labelY + 3.2));
          pt.setAttribute("text-anchor", "middle");
          pt.textContent = txt;
          pillG.append(pr, pt);
          labelGroup.appendChild(pillG);
        }}
      }});

      // 4. Render crisp node cards above inactive edges
      const q = filterText.trim().toLowerCase();
      ARCHIFY_IR.nodes.forEach((node) => {{
        const p = pos[node.id];
        if (!p) return;
        const haystack = `${{node.label}} ${{node.technology}} ${{node.summary}} ${{node.evidence.map((e) => e.path).join(" ")}}`.toLowerCase();
        const searchMatched = !q || haystack.includes(q);
        const focusMatched = !selectedNodeId || activeNodeIds.has(node.id);
        const dimmed = !searchMatched || (!q && !focusMatched);

        const g = document.createElementNS(ns, "g");
        let cls = "node-box";
        if (selectedNodeId === node.id) cls += " selected";
        if (dimmed) cls += " dimmed";
        g.setAttribute("class", cls);
        g.addEventListener("click", () => {{
          selectedNodeId = node.id;
          showEvidence(node);
          renderDiagram(document.getElementById("nodeSearch").value);
        }});

        const nr = document.createElementNS(ns, "rect");
        nr.setAttribute("class", "card-bg");
        nr.setAttribute("x", String(p.x));
        nr.setAttribute("y", String(p.y));
        nr.setAttribute("width", String(p.w));
        nr.setAttribute("height", String(p.h));
        nr.setAttribute("rx", "9");
        nr.setAttribute("stroke", p.color);
        nr.setAttribute("stroke-width", "1.6");
        g.appendChild(nr);

        // Left accent stripe
        const stripe = document.createElementNS(ns, "rect");
        stripe.setAttribute("x", String(p.x));
        stripe.setAttribute("y", String(p.y));
        stripe.setAttribute("width", "4.5");
        stripe.setAttribute("height", String(p.h));
        stripe.setAttribute("rx", "2");
        stripe.setAttribute("fill", p.color);
        g.appendChild(stripe);

        const maxTitleChars = Math.max(18, Math.floor((p.w - 22) / 6.8));
        const titleLines = wrapText(node.label, maxTitleChars);
        titleLines.forEach((line, i) => {{
          const t = document.createElementNS(ns, "text");
          t.setAttribute("class", "node-title");
          t.setAttribute("x", String(p.x + 12));
          t.setAttribute("y", String(p.y + 22 + i * 15));
          t.textContent = line;
          g.appendChild(t);
        }});

        const maxTechChars = Math.max(20, Math.floor((p.w - 22) / 5.7));
        const techText = node.technology.length > maxTechChars ? node.technology.slice(0, maxTechChars - 1) + "…" : node.technology;
        const tTech = document.createElementNS(ns, "text");
        tTech.setAttribute("class", "node-tech");
        tTech.setAttribute("x", String(p.x + 12));
        tTech.setAttribute("y", String(p.y + (titleLines.length > 1 ? 54 : 44)));
        tTech.textContent = techText;
        g.appendChild(tTech);

        const tEv = document.createElementNS(ns, "text");
        tEv.setAttribute("x", String(p.x + 12));
        tEv.setAttribute("y", String(p.y + p.h - 10));
        tEv.setAttribute("fill", p.color);
        tEv.setAttribute("font-size", "9.5");
        tEv.setAttribute("font-weight", "600");
        tEv.textContent = `${{node.evidence.length}} verified file(s) · ${{node.kind}}`;
        g.appendChild(tEv);

        nodeGroup.appendChild(g);
      }});
    }}

    function showEvidence(node) {{
      const drawer = document.getElementById("evidenceDrawer");
      const relEdges = ARCHIFY_IR.edges.filter((e) => e.from === node.id || e.to === node.id);
      drawer.innerHTML = "";

      const h = document.createElement("h4");
      h.textContent = node.label;
      drawer.appendChild(h);

      const tech = document.createElement("p");
      tech.className = "muted";
      tech.textContent = `${{node.technology}} · boundary: ${{node.boundary}}`;
      drawer.appendChild(tech);

      const sum = document.createElement("p");
      sum.textContent = node.summary;
      drawer.appendChild(sum);

      const evHeading = document.createElement("strong");
      evHeading.textContent = "Verified Code Evidence:";
      drawer.appendChild(evHeading);

      node.evidence.forEach((ev) => {{
        const div = document.createElement("div");
        div.className = "evidence-item";
        const code = document.createElement("code");
        code.textContent = ev.path;
        const br = document.createElement("br");
        const role = document.createElement("span");
        role.className = "muted";
        role.textContent = ev.role;
        div.append(code, br, role);
        drawer.appendChild(div);
      }});

      if (relEdges.length > 0) {{
        const eHeading = document.createElement("p");
        eHeading.innerHTML = "<strong>Connected Interfaces &amp; Security Controls:</strong>";
        drawer.appendChild(eHeading);
        relEdges.forEach((edge) => {{
          const div = document.createElement("div");
          div.className = "evidence-item";
          const dir = edge.from === node.id ? "OUT →" : "← IN";
          const peer = edge.from === node.id ? edge.to : edge.from;
          div.textContent = `${{dir}} ${{peer}} [${{edge.protocol}}] · ${{edge.control || "n/a"}}`;
          drawer.appendChild(div);
        }});
      }}
    }}

    document.getElementById("themeToggle").addEventListener("click", () => {{
      const root = document.documentElement;
      root.setAttribute("data-theme", root.getAttribute("data-theme") === "dark" ? "light" : "dark");
    }});
    document.getElementById("nodeSearch").addEventListener("input", (e) => renderDiagram(e.target.value));
    document.getElementById("zoomIn").addEventListener("click", () => {{ zoom = Math.min(1.8, zoom + 0.15); renderDiagram(document.getElementById("nodeSearch").value); }});
    document.getElementById("zoomOut").addEventListener("click", () => {{ zoom = Math.max(0.6, zoom - 0.15); renderDiagram(document.getElementById("nodeSearch").value); }});
    document.getElementById("zoomReset").addEventListener("click", () => {{ zoom = 1; renderDiagram(document.getElementById("nodeSearch").value); }});
    document.getElementById("toggleLabels").addEventListener("click", (e) => {{
      showAllLabels = !showAllLabels;
      e.target.textContent = showAllLabels ? "Hide Unfocused Labels" : "Show All Edge Labels";
      renderDiagram(document.getElementById("nodeSearch").value);
    }});
    document.getElementById("clearSelection").addEventListener("click", () => {{
      selectedNodeId = null;
      renderDiagram(document.getElementById("nodeSearch").value);
    }});
    document.getElementById("pluginFilter").addEventListener("input", (e) => {{
      const q = e.target.value.toLowerCase();
      document.querySelectorAll("#pluginTable tbody tr").forEach((tr) => {{
        tr.style.display = tr.textContent.toLowerCase().includes(q) ? "" : "none";
      }});
    }});

    renderDiagram();
    if (ARCHIFY_IR.nodes.length > 0) showEvidence(ARCHIFY_IR.nodes[0]);

    const LIFE_OF_A_TOKEN_DATA = {token_data_safe};
    let activeTokenLayer = LIFE_OF_A_TOKEN_DATA.layers[0].id;
    let activeTokenStage = "all";

    function svgEl(tag, attrs, text) {{
      const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
      if (attrs) {{
        Object.entries(attrs).forEach(([k, v]) => el.setAttribute(k, String(v)));
      }}
      if (text !== undefined) el.textContent = text;
      return el;
    }}

    function renderTokenDiagram() {{
      const svg = document.getElementById("tokenFlowSvg");
      if (!svg) return;
      svg.innerHTML = "";

      const layers = LIFE_OF_A_TOKEN_DATA.layers;
      const active = layers.find((l) => l.id === activeTokenLayer) || layers[0];

      const defs = svgEl("defs");
      const marker = svgEl("marker", {{
        id: "token-arrow-green",
        viewBox: "0 0 10 10",
        refX: 7,
        refY: 5,
        markerWidth: 6,
        markerHeight: 6,
        orient: "auto-start-reverse",
      }});
      marker.appendChild(svgEl("path", {{ d: "M 0 1 L 8 5 L 0 9 z", fill: "#16a34a" }}));
      defs.appendChild(marker);
      svg.appendChild(defs);

      const g = svgEl("g");
      svg.appendChild(g);

      g.appendChild(svgEl("text", {{ x: 120, y: 28, fill: "#22c55e", "font-size": 13, "font-style": "italic" }},
        "1. Project sources enter and fan out across 6 parallel deterministic parsers (0 LLM tokens)"));

      g.appendChild(svgEl("rect", {{
        x: 330, y: 54, width: 300, height: 38, rx: 10,
        fill: "var(--surface)", stroke: "var(--muted)", "stroke-dasharray": "6 4", "stroke-width": 1.5,
      }}));
      g.appendChild(svgEl("text", {{
        x: 480, y: 78, "text-anchor": "middle", fill: "var(--text)", "font-size": 13, "font-weight": 600,
      }}, "Ingest · Normalize · Filter Boilerplate"));

      g.appendChild(svgEl("line", {{ x1: 480, y1: 92, x2: 480, y2: 124, stroke: "#16a34a", "stroke-width": 2 }}));
      g.appendChild(svgEl("line", {{ x1: 125, y1: 124, x2: 835, y2: 124, stroke: "#16a34a", "stroke-width": 2 }}));
      g.appendChild(svgEl("text", {{ x: 500, y: 114, fill: "#22c55e", "font-size": 12, "font-style": "italic" }},
        "parallel fan-out (click any lane to inspect)"));

      g.appendChild(svgEl("rect", {{
        x: 44, y: 138, width: 872, height: 160, rx: 16,
        fill: "none", stroke: "#3b82f6", "stroke-width": 2, "stroke-dasharray": "8 4",
      }}));
      g.appendChild(svgEl("text", {{ x: 60, y: 156, fill: "#38bdf8", "font-size": 11.5, "font-weight": 700 }},
        "PARALLEL STATIC PARSING (0 LLM TOKENS · RUNS EVEN OFFLINE)"));

      layers.forEach((layer, idx) => {{
        const cx = 125 + idx * 142;
        const bx = cx - 64;
        const isSel = layer.id === active.id;
        const laneG = svgEl("g", {{
          class: "token-lane",
          role: "button",
          tabindex: "0",
          "aria-label": `Inspect ${{layer.label}} parser lane`,
        }});
        const selectLane = () => {{
          activeTokenLayer = layer.id;
          renderTokenLayerControls();
          renderTokenDiagram();
          renderTokenInspector();
        }};
        laneG.addEventListener("click", selectLane);
        laneG.addEventListener("keydown", (e) => {{
          if (e.key === "Enter" || e.key === " ") {{
            e.preventDefault();
            selectLane();
          }}
        }});

        laneG.appendChild(svgEl("line", {{
          x1: cx, y1: 124, x2: cx, y2: 168,
          stroke: isSel ? layer.accent : "#16a34a",
          "stroke-width": isSel ? 2.6 : 1.7,
          "marker-end": "url(#token-arrow-green)",
        }}));
        laneG.appendChild(svgEl("rect", {{
          x: bx, y: 172, width: 128, height: 92, rx: 11,
          fill: "var(--surface)", stroke: layer.accent,
          "stroke-width": isSel ? 3 : 1.5,
          "stroke-opacity": isSel ? 1 : 0.7,
        }}));
        laneG.appendChild(svgEl("text", {{
          x: cx, y: 196, "text-anchor": "middle", fill: layer.accent, "font-size": 12.5, "font-weight": 700,
        }}, layer.label));
        laneG.appendChild(svgEl("text", {{
          x: cx, y: 216, "text-anchor": "middle", fill: "var(--muted)", "font-size": 10,
        }}, layer.inputChips[0]));
        laneG.appendChild(svgEl("text", {{
          x: cx, y: 233, "text-anchor": "middle", fill: "var(--text)", "font-size": 10,
        }}, `↓ ${{layer.extractedChips[0]}}`));
        laneG.appendChild(svgEl("text", {{
          x: cx, y: 250, "text-anchor": "middle", fill: "var(--muted)", "font-size": 9.5,
        }}, layer.extractedChips[1]));
        laneG.appendChild(svgEl("line", {{
          x1: cx, y1: 264, x2: cx, y2: 322,
          stroke: isSel ? layer.accent : "#16a34a",
          "stroke-width": isSel ? 2.6 : 1.7,
        }}));
        g.appendChild(laneG);
      }});

      g.appendChild(svgEl("line", {{ x1: 125, y1: 322, x2: 835, y2: 322, stroke: "#16a34a", "stroke-width": 2 }}));
      g.appendChild(svgEl("line", {{
        x1: 480, y1: 322, x2: 480, y2: 352, stroke: "#16a34a", "stroke-width": 2,
        "marker-end": "url(#token-arrow-green)",
      }}));
      g.appendChild(svgEl("rect", {{
        x: 430, y: 356, width: 100, height: 30, rx: 8,
        fill: "var(--surface)", stroke: "var(--muted)", "stroke-width": 1.6,
      }}));
      g.appendChild(svgEl("text", {{
        x: 480, y: 376, "text-anchor": "middle", fill: "var(--text)", "font-size": 13, "font-weight": 700,
      }}, "merge"));
      g.appendChild(svgEl("text", {{ x: 544, y: 368, fill: "#22c55e", "font-size": 12, "font-style": "italic" }},
        "all 6 parallel tracks converge into one unified"));
      g.appendChild(svgEl("text", {{ x: 544, y: 384, fill: "#22c55e", "font-size": 12, "font-style": "italic" }},
        "AST Index + FactManifest + DB Schemas + ADR Priors"));

      g.appendChild(svgEl("rect", {{
        x: 96, y: 404, width: 796, height: 346, rx: 18,
        fill: "none", stroke: "#3b82f6", "stroke-width": 2,
      }}));
      g.appendChild(svgEl("path", {{
        d: "M 480 422 L 136 422 L 136 716 L 424 716",
        fill: "none", stroke: "#16a34a", "stroke-width": 2, "marker-end": "url(#token-arrow-green)",
      }}));
      g.appendChild(svgEl("text", {{ x: 150, y: 544, fill: "#22c55e", "font-size": 11.5, "font-style": "italic" }},
        "← static ground-truth bypass"));
      g.appendChild(svgEl("text", {{ x: 150, y: 560, fill: "#22c55e", "font-size": 11.5, "font-style": "italic" }},
        "(skips LLM so hard facts"));
      g.appendChild(svgEl("text", {{ x: 150, y: 576, fill: "#22c55e", "font-size": 11.5, "font-style": "italic" }},
        "can never be hallucinated)"));

      g.appendChild(svgEl("line", {{
        x1: 480, y1: 386, x2: 480, y2: 438, stroke: "#16a34a", "stroke-width": 2,
        "marker-end": "url(#token-arrow-green)",
      }}));
      g.appendChild(svgEl("rect", {{
        x: 250, y: 442, width: 460, height: 44, rx: 10,
        fill: "var(--surface)", stroke: "var(--muted)", "stroke-dasharray": "6 4", "stroke-width": 1.5,
      }}));
      g.appendChild(svgEl("text", {{
        x: 480, y: 469, "text-anchor": "middle", fill: "var(--text)", "font-size": 13, "font-weight": 600,
      }}, "Input Guardrails & Bounded Context Packet"));

      g.appendChild(svgEl("line", {{
        x1: 480, y1: 486, x2: 480, y2: 520, stroke: "#16a34a", "stroke-width": 2,
        "marker-end": "url(#token-arrow-green)",
      }}));
      g.appendChild(svgEl("text", {{ x: 496, y: 508, fill: "#22c55e", "font-size": 12, "font-style": "italic" }},
        "only block that spends LLM tokens"));

      g.appendChild(svgEl("rect", {{
        x: 250, y: 524, width: 460, height: 72, rx: 14,
        fill: "var(--surface)", stroke: "#f97316", "stroke-width": 2.2,
      }}));
      g.appendChild(svgEl("text", {{
        x: 480, y: 551, "text-anchor": "middle", fill: "#f97316", "font-size": 14.5, "font-weight": 700,
      }}, "LLM Synthesis · TOGAF BAITS & Domain Estimation"));
      g.appendChild(svgEl("text", {{
        x: 480, y: 573, "text-anchor": "middle", fill: "var(--muted)", "font-size": 11.5,
      }}, `Focused lens: ${{active.baitsTarget}} · Domains → Services → Microservices`));

      g.appendChild(svgEl("line", {{
        x1: 480, y1: 596, x2: 480, y2: 626, stroke: "#16a34a", "stroke-width": 2,
        "marker-end": "url(#token-arrow-green)",
      }}));
      g.appendChild(svgEl("rect", {{
        x: 250, y: 630, width: 460, height: 44, rx: 10,
        fill: "var(--surface)", stroke: "var(--muted)", "stroke-dasharray": "6 4", "stroke-width": 1.5,
      }}));
      g.appendChild(svgEl("text", {{
        x: 480, y: 657, "text-anchor": "middle", fill: "var(--text)", "font-size": 13, "font-weight": 600,
      }}, "Output Guardrails & Schema Validation"));

      g.appendChild(svgEl("line", {{
        x1: 480, y1: 674, x2: 480, y2: 698, stroke: "#16a34a", "stroke-width": 2,
        "marker-end": "url(#token-arrow-green)",
      }}));
      g.appendChild(svgEl("rect", {{
        x: 428, y: 702, width: 104, height: 28, rx: 8,
        fill: "var(--surface)", stroke: "var(--muted)", "stroke-width": 1.6,
      }}));
      g.appendChild(svgEl("text", {{
        x: 480, y: 721, "text-anchor": "middle", fill: "var(--text)", "font-size": 12.5, "font-weight": 700,
      }}, "reconcile"));
      g.appendChild(svgEl("text", {{ x: 546, y: 714, fill: "#22c55e", "font-size": 12, "font-style": "italic" }},
        "static ground truth merges back → Confirmed,"));
      g.appendChild(svgEl("text", {{ x: 546, y: 729, fill: "#22c55e", "font-size": 12, "font-style": "italic" }},
        "Shadow Architecture & Documentation Drift"));

      g.appendChild(svgEl("line", {{ x1: 480, y1: 730, x2: 480, y2: 778, stroke: "#16a34a", "stroke-width": 2 }}));
      g.appendChild(svgEl("line", {{ x1: 170, y1: 778, x2: 790, y2: 778, stroke: "#16a34a", "stroke-width": 2 }}));

      [
        [170, "2D / 3D Diagrams", "TOGAF BAITS"],
        [376, "Domain & Microservice Map", "LLM + Static"],
        [584, "ER Schema & CFG", "Code Deep Dive"],
        [790, "Specs & Telemetry", "CALM · Structurizr · C4"],
      ].forEach(([xPos, title, sub]) => {{
        g.appendChild(svgEl("line", {{
          x1: xPos, y1: 778, x2: xPos, y2: 808, stroke: "#16a34a", "stroke-width": 1.8,
          "marker-end": "url(#token-arrow-green)",
        }}));
        g.appendChild(svgEl("rect", {{
          x: xPos - 92, y: 812, width: 184, height: 52, rx: 10,
          fill: "var(--surface)", stroke: "#10b981", "stroke-width": 1.8,
        }}));
        g.appendChild(svgEl("text", {{
          x: xPos, y: 835, "text-anchor": "middle", fill: "var(--text)", "font-size": 12, "font-weight": 700,
        }}, title));
        g.appendChild(svgEl("text", {{
          x: xPos, y: 852, "text-anchor": "middle", fill: "var(--muted)", "font-size": 10.5,
        }}, sub));
      }});
    }}

    function renderTokenLayerControls() {{
      const container = document.getElementById("tokenLayerButtons");
      if (!container) return;
      container.innerHTML = "";
      LIFE_OF_A_TOKEN_DATA.layers.forEach((layer) => {{
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "token-btn" + (layer.id === activeTokenLayer ? " active" : "");
        btn.textContent = layer.label;
        btn.addEventListener("click", () => {{
          activeTokenLayer = layer.id;
          renderTokenLayerControls();
          renderTokenDiagram();
          renderTokenInspector();
        }});
        container.appendChild(btn);
      }});
    }}

    function renderTokenInspector() {{
      const inspector = document.getElementById("tokenLayerInspector");
      const baitsBadge = document.getElementById("tokenBaitsBadge");
      const compBadge = document.getElementById("tokenCompressionBadge");
      if (!inspector) return;
      const layer = LIFE_OF_A_TOKEN_DATA.layers.find((l) => l.id === activeTokenLayer) || LIFE_OF_A_TOKEN_DATA.layers[0];
      if (baitsBadge) baitsBadge.textContent = layer.baitsTarget;
      if (compBadge) compBadge.textContent = layer.compressionBadge;

      inspector.innerHTML = "";
      const makeBox = (heading, bodyText, chips, listItems) => {{
        const box = document.createElement("div");
        box.className = "token-detail-box";
        box.style.borderTop = `3px solid ${{layer.accent}}`;
        const h = document.createElement("h4");
        h.textContent = heading;
        box.appendChild(h);
        if (bodyText) {{
          const p = document.createElement("p");
          p.textContent = bodyText;
          box.appendChild(p);
        }}
        if (chips && chips.length) {{
          const row = document.createElement("div");
          row.className = "token-chip-row";
          chips.forEach((c) => {{
            const span = document.createElement("span");
            span.className = "token-chip";
            span.textContent = c;
            row.appendChild(span);
          }});
          box.appendChild(row);
        }}
        if (listItems && listItems.length) {{
          const ul = document.createElement("ul");
          listItems.forEach((item) => {{
            const li = document.createElement("li");
            li.textContent = item;
            ul.appendChild(li);
          }});
          box.appendChild(ul);
        }}
        return box;
      }};

      inspector.appendChild(makeBox(`1. ${{layer.label}} Inputs`, layer.inputs, layer.inputChips, null));
      inspector.appendChild(makeBox("2. Static Extraction (0 LLM Tokens)", layer.staticExtraction, layer.extractedChips, null));
      inspector.appendChild(makeBox("3. Validations & Guardrails", null, null, layer.validations));
      inspector.appendChild(makeBox("4. Language Model Context & Outputs", layer.llmContext, layer.outputs, null));
    }}

    function renderTokenStages() {{
      const btnWrap = document.getElementById("tokenStageButtons");
      const listWrap = document.getElementById("tokenStagesContainer");
      if (!btnWrap || !listWrap) return;

      btnWrap.innerHTML = "";
      const allBtn = document.createElement("button");
      allBtn.type = "button";
      allBtn.className = "token-btn" + (activeTokenStage === "all" ? " active" : "");
      allBtn.textContent = "All 6 Stages";
      allBtn.addEventListener("click", () => {{
        activeTokenStage = "all";
        renderTokenStages();
      }});
      btnWrap.appendChild(allBtn);

      LIFE_OF_A_TOKEN_DATA.stages.forEach((st) => {{
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "token-btn" + (activeTokenStage === st.step ? " active" : "");
        btn.textContent = `${{st.step}}. ${{st.title}}`;
        btn.addEventListener("click", () => {{
          activeTokenStage = st.step;
          renderTokenStages();
        }});
        btnWrap.appendChild(btn);
      }});

      listWrap.innerHTML = "";
      const visible = activeTokenStage === "all"
        ? LIFE_OF_A_TOKEN_DATA.stages
        : LIFE_OF_A_TOKEN_DATA.stages.filter((s) => s.step === activeTokenStage);
      visible.forEach((st) => {{
        const card = document.createElement("article");
        card.className = "token-stage-card";
        const hdr = document.createElement("div");
        hdr.className = "row-between";
        const h4 = document.createElement("h4");
        h4.textContent = `Stage ${{st.step}}: ${{st.title}}`;
        const pill = document.createElement("span");
        pill.className = "pill pill-ok";
        pill.textContent = st.tokenBudget;
        hdr.append(h4, pill);
        card.appendChild(hdr);

        const summary = document.createElement("p");
        summary.textContent = st.summary;
        card.appendChild(summary);

        const ul = document.createElement("ul");
        st.whatHappens.forEach((item) => {{
          const li = document.createElement("li");
          li.textContent = item;
          ul.appendChild(li);
        }});
        card.appendChild(ul);

        const out = document.createElement("p");
        out.className = "muted";
        out.style.marginBottom = "0";
        const strong = document.createElement("strong");
        strong.textContent = "Output: ";
        out.append(strong, document.createTextNode(st.outputArtifact));
        card.appendChild(out);

        listWrap.appendChild(card);
      }});
    }}

    renderTokenLayerControls();
    renderTokenDiagram();
    renderTokenInspector();
    renderTokenStages();
  </script>
</body>
</html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Archify-compatible Docs-as-Code builder & verifier")
    parser.add_argument("--check", action="store_true", help="Fail if README.md/readme.html/checksums are stale")
    parser.add_argument("--diff", nargs=2, metavar=("BEFORE_VER", "AFTER_VER"), help="Emit Before/Delta/After diff")
    args = parser.parse_args()

    versions = load_json(VERSIONS_PATH)
    if args.diff:
        before_path = ARCHIFY_DIR / "snapshots" / args.diff[0] / "architecture.json"
        after_path = ARCHIFY_DIR / "snapshots" / args.diff[1] / "architecture.json"
        diff = diff_snapshots(load_json(before_path), load_json(after_path))
        print(json.dumps(diff, indent=2))
        return 0

    latest_ver = versions["latest"]
    snapshot_path = ARCHIFY_DIR / "snapshots" / latest_ver / "architecture.json"
    ir = load_json(snapshot_path)

    errors = validate_archify_ir(ir)
    if errors:
        print("Archify IR validation failed:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    digest = canonical_sha256(ir)
    for entry in versions["versions"]:
        if entry["version"] == latest_ver:
            entry["sha256"] = digest
            entry["nodeCount"] = len(ir["nodes"])
            entry["edgeCount"] = len(ir["edges"])
            entry["adrCount"] = len(ir["adrs"])

    plugins, endpoints = introspect_runtime()
    rendered_svg = render_archify_svg_from_ir(ir, digest)
    rendered_token_svg = render_life_of_a_token_svg()
    rendered_md = render_readme_md(ir, versions, digest, plugins, endpoints)
    rendered_html = render_readme_html(ir, versions, digest, plugins, endpoints)
    rendered_versions = json.dumps(versions, indent=2) + "\n"

    if args.check:
        stale: List[str] = []
        if not ARCHIFY_SVG_PATH.exists() or ARCHIFY_SVG_PATH.read_text(encoding="utf-8") != rendered_svg:
            stale.append("docs/archify-system-architecture.svg")
        if (
            not LIFE_OF_A_TOKEN_SVG_PATH.exists()
            or LIFE_OF_A_TOKEN_SVG_PATH.read_text(encoding="utf-8") != rendered_token_svg
        ):
            stale.append("docs/life-of-a-token.svg")
        if not README_MD_PATH.exists() or README_MD_PATH.read_text(encoding="utf-8") != rendered_md:
            stale.append("README.md")
        if not README_HTML_PATH.exists() or README_HTML_PATH.read_text(encoding="utf-8") != rendered_html:
            stale.append("readme.html")
        if VERSIONS_PATH.read_text(encoding="utf-8") != rendered_versions:
            stale.append(".archify/versions.json")
        if stale:
            print(f"Docs-as-Code drift detected in: {', '.join(stale)}. Run `make docs`.", file=sys.stderr)
            return 1
        print(f"Docs-as-Code OK ({latest_ver}, sha256={digest[:16]})")
        return 0

    ARCHIFY_SVG_PATH.parent.mkdir(parents=True, exist_ok=True)
    ARCHIFY_SVG_PATH.write_text(rendered_svg, encoding="utf-8")
    LIFE_OF_A_TOKEN_SVG_PATH.write_text(rendered_token_svg, encoding="utf-8")
    VERSIONS_PATH.write_text(rendered_versions, encoding="utf-8")
    README_MD_PATH.write_text(rendered_md, encoding="utf-8")
    README_HTML_PATH.write_text(rendered_html, encoding="utf-8")
    print(
        f"Generated docs/archify-system-architecture.svg, docs/life-of-a-token.svg, README.md, and readme.html "
        f"from Archify IR {latest_ver} (sha256={digest[:16]})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
