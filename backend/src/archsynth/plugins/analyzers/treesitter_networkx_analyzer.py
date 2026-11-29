"""Polyglot Tree-sitter + NetworkX codebase analyzer and graph representation builder.

Uses ``tree-sitter`` (with ``tree-sitter-language-pack`` or ``tree-sitter-languages`` when
installed, or a deterministic polyglot AST/regex fallback) to parse symbols (classes,
interfaces, functions, imports) across Python, TypeScript/JavaScript, Go, Java, and Rust,
then constructs a directed ``networkx.DiGraph`` (with stdlib fallback) to compute centrality,
bounded-context communities, circular dependencies, and a serializable node-link graph.
"""

from __future__ import annotations

import ast
import importlib
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from archsynth.domain.models import IngestedArtifact
from archsynth.domain.ontology import (
    ArchitectureOntology,
    OntologyEntity,
    OntologyEntityKind,
    OntologyRelation,
    RelationPredicate,
    slugify_id,
)

logger = logging.getLogger(__name__)

EXT_TO_LANGUAGE: Dict[str, str] = {
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".js": "javascript",
    ".jsx": "javascript",
    ".go": "go",
    ".java": "java",
    ".rs": "rust",
}

TS_CLASS_RE = re.compile(r"\b(?:class|interface|type)\s+([A-Za-z_][A-Za-z0-9_]*)")
TS_FUNC_RE = re.compile(r"\b(?:function|const|let)\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:=|\()")
TS_IMPORT_RE = re.compile(r"""(?:import\s+.*?\s+from\s+|require\(\s*)['"]([^'"]+)['"]""")
GO_TYPE_RE = re.compile(r"\btype\s+([A-Za-z_][A-Za-z0-9_]*)\s+(?:struct|interface)\b")
GO_FUNC_RE = re.compile(r"\bfunc\s+(?:\([^)]*\)\s*)?([A-Za-z_][A-Za-z0-9_]*)\s*\(")
GO_IMPORT_RE = re.compile(r'"([^"]+)"')
JAVA_TYPE_RE = re.compile(r"\b(?:class|interface|enum|record)\s+([A-Za-z_][A-Za-z0-9_]*)")
JAVA_IMPORT_RE = re.compile(r"^\s*import\s+([A-Za-z0-9_.]+);", flags=re.MULTILINE)
RUST_TYPE_RE = re.compile(r"\b(?:struct|enum|trait)\s+([A-Za-z_][A-Za-z0-9_]*)")
RUST_FUNC_RE = re.compile(r"\bfn\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")
RUST_USE_RE = re.compile(r"\buse\s+([A-Za-z0-9_:]+)")


@dataclass
class ParsedFileSymbols:
    """Extracted symbols and imports for a single source file."""

    path: str
    language: str
    classes: List[str] = field(default_factory=list)
    functions: List[str] = field(default_factory=list)
    imports: List[str] = field(default_factory=list)
    parser_backend: str = "fallback"


def _load_treesitter_parser(language: str) -> Optional[Any]:
    """Return a configured Tree-sitter parser for ``language`` if installed, else None."""
    for pkg_name in ("tree_sitter_language_pack", "tree_sitter_languages"):
        try:
            mod: Any = importlib.import_module(pkg_name)
            get_parser = getattr(mod, "get_parser", None)
            if callable(get_parser):
                return get_parser(language)
        except Exception as exc:
            logger.debug("Tree-sitter parser %s unavailable for %s: %s", pkg_name, language, exc)
    return None


def _walk_treesitter_node(node: Any, source_bytes: bytes, out: ParsedFileSymbols) -> None:
    """Extract classes, functions, and imports from a Tree-sitter CST."""
    ntype = getattr(node, "type", "")
    text_slice = source_bytes[node.start_byte : node.end_byte].decode("utf-8", errors="ignore")
    name_node = node.child_by_field_name("name") if hasattr(node, "child_by_field_name") else None
    name_text = (
        source_bytes[name_node.start_byte : name_node.end_byte].decode("utf-8", errors="ignore")
        if name_node is not None
        else ""
    )

    if ntype in {
        "class_definition",
        "class_declaration",
        "interface_declaration",
        "struct_item",
        "trait_item",
        "type_spec",
    }:
        if name_text:
            out.classes.append(name_text)
    elif ntype in {
        "function_definition",
        "function_declaration",
        "method_declaration",
        "function_item",
    }:
        if name_text:
            out.functions.append(name_text)
    elif "import" in ntype or ntype == "use_declaration":
        cleaned = text_slice.strip().splitlines()[0][:120]
        if cleaned:
            out.imports.append(cleaned)

    for child in getattr(node, "children", ()):
        _walk_treesitter_node(child, source_bytes, out)


def _parse_with_fallback(path: str, language: str, content: str) -> ParsedFileSymbols:
    """Deterministic polyglot symbol & import extractor when tree-sitter grammar is unavailable."""
    out = ParsedFileSymbols(path=path, language=language, parser_backend="polyglot_fallback")
    if language == "python":
        try:
            tree = ast.parse(content)
        except SyntaxError:
            return out
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                out.classes.append(node.name)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                out.functions.append(node.name)
            elif isinstance(node, ast.Import):
                out.imports.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                out.imports.append(node.module)
        return out

    if language in {"typescript", "tsx", "javascript"}:
        out.classes = TS_CLASS_RE.findall(content)[:40]
        out.functions = TS_FUNC_RE.findall(content)[:60]
        out.imports = TS_IMPORT_RE.findall(content)[:60]
    elif language == "go":
        out.classes = GO_TYPE_RE.findall(content)[:40]
        out.functions = GO_FUNC_RE.findall(content)[:60]
        out.imports = GO_IMPORT_RE.findall(content)[:60]
    elif language == "java":
        out.classes = JAVA_TYPE_RE.findall(content)[:40]
        out.imports = JAVA_IMPORT_RE.findall(content)[:60]
    elif language == "rust":
        out.classes = RUST_TYPE_RE.findall(content)[:40]
        out.functions = RUST_FUNC_RE.findall(content)[:60]
        out.imports = RUST_USE_RE.findall(content)[:60]
    return out


def parse_file_with_treesitter(path: str, content: str) -> Optional[ParsedFileSymbols]:
    """Parse a source file via Tree-sitter (if installed) or deterministic polyglot fallback."""
    ext = Path(path).suffix.lower()
    language = EXT_TO_LANGUAGE.get(ext)
    if not language:
        return None
    parser = _load_treesitter_parser(language)
    if parser is not None:
        try:
            raw = content.encode("utf-8", errors="ignore")
            tree = parser.parse(raw)
            out = ParsedFileSymbols(path=path, language=language, parser_backend="tree_sitter")
            _walk_treesitter_node(tree.root_node, raw, out)
            return out
        except Exception as exc:
            logger.debug("Tree-sitter parse fallback for %s (%s): %s", path, language, exc)
    return _parse_with_fallback(path, language, content)


def _resolve_import_target(imp: str, file_paths: Sequence[str]) -> Optional[str]:
    """Match an import string to an internal repository file path when possible."""
    norm = imp.replace("\\", "/").replace("::", "/").replace(".", "/").strip("/")
    tokens = [t for t in norm.split("/") if t and t not in {"import", "from", "use", "crate"}]
    if not tokens:
        return None
    leaf = tokens[-1].lower()
    for fp in file_paths:
        stem = Path(fp).stem.lower()
        if stem == leaf or fp.lower().endswith(f"/{leaf}.py") or fp.lower().endswith(f"/{leaf}.ts"):
            return fp
    return None


def _build_networkx_graph(
    parsed_files: List[ParsedFileSymbols],
) -> Tuple[str, Dict[str, float], List[List[str]], List[List[str]], Dict[str, Any]]:
    """Build a NetworkX DiGraph (or stdlib fallback) and compute centrality, cycles, and communities."""
    file_paths = [pf.path for pf in parsed_files]
    edges: List[Tuple[str, str]] = []
    for pf in parsed_files:
        seen_targets: Set[str] = set()
        for imp in pf.imports:
            target = _resolve_import_target(imp, file_paths)
            if target and target != pf.path and target not in seen_targets:
                seen_targets.add(target)
                edges.append((pf.path, target))

    try:
        nx: Any = importlib.import_module("networkx")
        graph = nx.DiGraph()
        for pf in parsed_files:
            graph.add_node(
                pf.path,
                language=pf.language,
                classes=pf.classes[:15],
                functions=pf.functions[:20],
                symbol_count=len(pf.classes) + len(pf.functions),
            )
        for src, dst in edges:
            graph.add_edge(src, dst, relation="imports")

        centrality: Dict[str, float] = {
            str(k): round(float(v), 4) for k, v in nx.degree_centrality(graph).items()
        }
        cycles = [list(c) for _, c in zip(range(20), nx.simple_cycles(graph))]
        communities = [sorted(str(n) for n in comp) for comp in nx.weakly_connected_components(graph)]
        node_link = {
            "directed": True,
            "nodes": [{"id": n, **dict(graph.nodes[n])} for n in graph.nodes],
            "links": [{"source": u, "target": v, "relation": "imports"} for u, v in graph.edges()],
        }
        return "networkx", centrality, cycles, communities, node_link
    except ImportError:
        return _build_stdlib_code_graph(parsed_files, edges)


def _detect_stdlib_cycles(nodes: Sequence[str], adj: Dict[str, Set[str]]) -> List[List[str]]:
    """Detect directed dependency cycles using DFS (capped at 20)."""
    cycles: List[List[str]] = []
    visited: Set[str] = set()
    in_stack: Set[str] = set()
    stack: List[str] = []

    def dfs(u: str) -> None:
        if len(cycles) >= 20:
            return
        visited.add(u)
        in_stack.add(u)
        stack.append(u)
        for v in sorted(adj[u]):
            if v in in_stack:
                cycles.append(stack[stack.index(v) :])
            elif v not in visited:
                dfs(v)
        stack.pop()
        in_stack.remove(u)

    for n in sorted(nodes):
        if n not in visited:
            dfs(n)
    return cycles


def _find_stdlib_communities(nodes: Sequence[str], undirected: Dict[str, Set[str]]) -> List[List[str]]:
    """Compute weakly connected component clusters."""
    seen: Set[str] = set()
    communities: List[List[str]] = []
    for n in sorted(nodes):
        if n in seen:
            continue
        comp: List[str] = []
        queue = [n]
        seen.add(n)
        while queue:
            cur = queue.pop()
            comp.append(cur)
            for nb in undirected[cur]:
                if nb not in seen:
                    seen.add(nb)
                    queue.append(nb)
        communities.append(sorted(comp))
    return communities


def _build_stdlib_code_graph(
    parsed_files: List[ParsedFileSymbols],
    edges: List[Tuple[str, str]],
) -> Tuple[str, Dict[str, float], List[List[str]], List[List[str]], Dict[str, Any]]:
    """Stdlib DiGraph fallback computing identical centrality, cycles, communities, and node-link JSON."""
    nodes = [pf.path for pf in parsed_files]
    adj: Dict[str, Set[str]] = {n: set() for n in nodes}
    undirected: Dict[str, Set[str]] = {n: set() for n in nodes}
    deg: Dict[str, int] = dict.fromkeys(nodes, 0)
    for src, dst in edges:
        adj[src].add(dst)
        undirected[src].add(dst)
        undirected[dst].add(src)
        deg[src] += 1
        deg[dst] += 1

    denom = max(1, len(nodes) - 1)
    centrality = {n: round(deg[n] / denom, 4) for n in nodes}
    communities = _find_stdlib_communities(nodes, undirected)
    cycles = _detect_stdlib_cycles(nodes, adj)

    node_link = {
        "directed": True,
        "nodes": [
            {
                "id": pf.path,
                "language": pf.language,
                "classes": pf.classes[:15],
                "functions": pf.functions[:20],
                "symbol_count": len(pf.classes) + len(pf.functions),
            }
            for pf in parsed_files
        ],
        "links": [{"source": u, "target": v, "relation": "imports"} for u, v in edges],
    }
    return "networkx_stdlib_fallback", centrality, cycles, communities, node_link


def analyze_codebase_with_treesitter_networkx(
    artifacts: Sequence[IngestedArtifact],
    ontology: ArchitectureOntology,
    root_system_id: str,
) -> Dict[str, Any]:
    """Analyze a polyglot codebase using Tree-sitter + NetworkX and enrich the ontology."""
    parsed_files: List[ParsedFileSymbols] = []
    for artifact in artifacts:
        if artifact.artifact_type != "code":
            continue
        parsed = parse_file_with_treesitter(artifact.title, artifact.content)
        if parsed is not None:
            parsed_files.append(parsed)

    if not parsed_files:
        return {
            "parser_backend": "none",
            "graph_backend": "none",
            "languages": [],
            "node_count": 0,
            "edge_count": 0,
            "community_count": 0,
            "cycles": [],
            "top_central_nodes": [],
            "graph": {"directed": True, "nodes": [], "links": []},
        }

    graph_backend, centrality, cycles, communities, node_link = _build_networkx_graph(parsed_files)
    parser_backends = sorted({pf.parser_backend for pf in parsed_files})
    community_lookup: Dict[str, int] = {}
    for idx, comp in enumerate(communities):
        for member in comp:
            community_lookup[member] = idx

    path_to_entity_id: Dict[str, str] = {}
    for pf in parsed_files:
        ent_id = slugify_id("comp", pf.path.replace("/", "-").replace(".", "-"))
        path_to_entity_id[pf.path] = ent_id
        score = centrality.get(pf.path, 0.0)
        comm_idx = community_lookup.get(pf.path, 0)
        ontology.upsert_entity(
            OntologyEntity(
                id=ent_id,
                name=pf.path,
                kind=OntologyEntityKind.COMPONENT,
                technology=f"{pf.language.capitalize()} (Tree-sitter + NetworkX)",
                description=(
                    f"{pf.language} module `{pf.path}`: {len(pf.classes)} classes/types, "
                    f"{len(pf.functions)} functions, centrality={score}, cluster={comm_idx}."
                ),
                parent_id=root_system_id,
                provenance=[pf.path],
                confidence=0.94,
                attributes={
                    "treesitter_networkx": {
                        "language": pf.language,
                        "parser_backend": pf.parser_backend,
                        "graph_backend": graph_backend,
                        "classes": pf.classes[:15],
                        "functions": pf.functions[:20],
                        "centrality": score,
                        "community": comm_idx,
                    }
                },
            )
        )
        ontology.upsert_relation(
            OntologyRelation(
                id=f"rel-{ent_id}-partof-{root_system_id}",
                source_id=ent_id,
                target_id=root_system_id,
                predicate=RelationPredicate.PART_OF,
                provenance=[pf.path],
            )
        )

    for link in node_link["links"]:
        src_id = path_to_entity_id.get(str(link["source"]))
        tgt_id = path_to_entity_id.get(str(link["target"]))
        if src_id and tgt_id and src_id != tgt_id:
            ontology.upsert_relation(
                OntologyRelation(
                    id=f"rel-{src_id}-nxdep-{tgt_id}",
                    source_id=src_id,
                    target_id=tgt_id,
                    predicate=RelationPredicate.DEPENDS_ON,
                    description=f"Code graph dependency: {link['source']} -> {link['target']}",
                    protocol="Tree-sitter + NetworkX",
                    provenance=[str(link["source"])],
                )
            )

    if cycles:
        ctrl_id = slugify_id("ctrl", "networkx-dependency-cycles")
        ontology.upsert_entity(
            OntologyEntity(
                id=ctrl_id,
                name="Dependency Cycles Detected (NetworkX)",
                kind=OntologyEntityKind.CONTROL,
                technology="Tree-sitter + NetworkX",
                description=(
                    f"Detected {len(cycles)} circular code dependency cycle(s) across repository modules."
                ),
                parent_id=root_system_id,
                provenance=["treesitter_networkx"],
                confidence=0.94,
                attributes={"cycles": cycles},
            )
        )

    ranked_nodes = sorted(
        centrality.items(),
        key=lambda item: (item[1], item[0]),
        reverse=True,
    )[:10]
    top_central = [
        {"node": k, "centrality": v, "community": community_lookup.get(k, 0)} for k, v in ranked_nodes
    ]

    return {
        "parser_backend": parser_backends[0] if len(parser_backends) == 1 else ",".join(parser_backends),
        "graph_backend": graph_backend,
        "languages": sorted({pf.language for pf in parsed_files}),
        "node_count": len(parsed_files),
        "edge_count": len(node_link["links"]),
        "community_count": len(communities),
        "cycles": cycles,
        "top_central_nodes": top_central,
        "graph": node_link,
    }
