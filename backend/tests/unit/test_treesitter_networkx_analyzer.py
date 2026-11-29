"""Unit tests for the polyglot Tree-sitter + NetworkX codebase analyzer."""

from __future__ import annotations

import importlib
import types
from typing import Any, Dict, List

import pytest

from archsynth.domain.models import IngestedArtifact
from archsynth.domain.ontology import (
    ArchitectureOntology,
    OntologyEntityKind,
    RelationPredicate,
)
from archsynth.plugins.analyzers.treesitter_networkx_analyzer import (
    analyze_codebase_with_treesitter_networkx,
)
from archsynth.plugins.ontology.native_graph import NativeGraphOntologyPlugin

pytestmark = pytest.mark.unit


def _polyglot_artifacts() -> List[IngestedArtifact]:
    return [
        IngestedArtifact(
            source_id="src-1",
            plugin_name="local_folder",
            artifact_type="code",
            title="src/api/routes.py",
            content=(
                "from service import OrderService\nclass RouteHandler:\n    pass\ndef handle():\n    pass\n"
            ),
        ),
        IngestedArtifact(
            source_id="src-1",
            plugin_name="local_folder",
            artifact_type="code",
            title="src/core/service.py",
            content="from routes import handle\nclass OrderService:\n    def create(self):\n        pass\n",
        ),
        IngestedArtifact(
            source_id="src-1",
            plugin_name="local_folder",
            artifact_type="code",
            title="web/App.tsx",
            content=(
                "import { apiClient } from './client';\n"
                "export interface AppProps {}\n"
                "export function App() {}\n"
            ),
        ),
        IngestedArtifact(
            source_id="src-1",
            plugin_name="local_folder",
            artifact_type="code",
            title="web/client.ts",
            content="export class ApiClient {}\nexport const fetchOrders = () => {};\n",
        ),
        IngestedArtifact(
            source_id="src-1",
            plugin_name="local_folder",
            artifact_type="code",
            title="svc/worker.go",
            content='package main\nimport "fmt"\ntype Worker struct{}\nfunc Run() {}\n',
        ),
        IngestedArtifact(
            source_id="src-1",
            plugin_name="local_folder",
            artifact_type="code",
            title="jvm/Ledger.java",
            content="import java.util.List;\npublic class Ledger {}\n",
        ),
        IngestedArtifact(
            source_id="src-1",
            plugin_name="local_folder",
            artifact_type="code",
            title="engine/lib.rs",
            content="use crate::Ledger;\npub struct Engine {}\npub fn start() {}\n",
        ),
    ]


def test_treesitter_networkx_polyglot_fallback_builds_graph_centrality_communities_and_cycles(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_import = importlib.import_module

    def _no_optional_deps(name: str, package: str | None = None) -> Any:
        if name in {"networkx", "tree_sitter_language_pack", "tree_sitter_languages"}:
            raise ImportError(f"{name} not installed")
        return real_import(name, package)

    monkeypatch.setattr(importlib, "import_module", _no_optional_deps)

    ontology = ArchitectureOntology(project_id="prj-ts", project_name="PolyglotApp")
    result = analyze_codebase_with_treesitter_networkx(
        artifacts=_polyglot_artifacts(),
        ontology=ontology,
        root_system_id="sys-polyglotapp",
    )

    assert result["parser_backend"] == "polyglot_fallback"
    assert result["graph_backend"] == "networkx_stdlib_fallback"
    assert result["node_count"] == 7
    assert result["edge_count"] >= 3
    assert result["community_count"] >= 2
    assert set(result["languages"]) >= {"python", "tsx", "typescript", "go", "java", "rust"}
    assert len(result["cycles"]) >= 1
    assert result["graph"]["directed"] is True
    assert len(result["graph"]["nodes"]) == 7

    depends_rels = [r for r in ontology.relations if r.predicate == RelationPredicate.DEPENDS_ON]
    assert len(depends_rels) >= 3
    controls = [e for e in ontology.entities if e.kind == OntologyEntityKind.CONTROL]
    assert any("NetworkX" in c.name for c in controls)


def test_treesitter_and_networkx_native_library_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    class _FakeNode:
        def __init__(
            self,
            ntype: str,
            start: int,
            end: int,
            name_node: Any = None,
            children: List[Any] | None = None,
        ) -> None:
            self.type = ntype
            self.start_byte = start
            self.end_byte = end
            self._name_node = name_node
            self.children = children or []

        def child_by_field_name(self, field_name: str) -> Any:
            return self._name_node if field_name == "name" else None

    class _FakeParser:
        def parse(self, raw: bytes) -> Any:
            text = raw.decode("utf-8")
            name_node = _FakeNode("identifier", 0, min(6, len(text)))
            cls_node = _FakeNode("class_definition", 0, len(text), name_node=name_node)
            fn_node = _FakeNode("function_definition", 0, len(text), name_node=name_node)
            imp_node = _FakeNode("import_statement", 0, len(text))
            root = _FakeNode("module", 0, len(text), children=[cls_node, fn_node, imp_node])
            return types.SimpleNamespace(root_node=root)

    class _FakeDiGraph:
        def __init__(self) -> None:
            self.nodes: Dict[str, Dict[str, Any]] = {}
            self._edges: List[tuple[str, str]] = []

        def add_node(self, node_id: str, **attrs: Any) -> None:
            self.nodes[node_id] = attrs

        def add_edge(self, u: str, v: str, **_attrs: Any) -> None:
            self._edges.append((u, v))

        def edges(self) -> List[tuple[str, str]]:
            return list(self._edges)

    fake_ts = types.SimpleNamespace(get_parser=lambda _lang: _FakeParser())
    fake_nx = types.SimpleNamespace(
        DiGraph=_FakeDiGraph,
        degree_centrality=lambda g: dict.fromkeys(g.nodes, 0.5),
        simple_cycles=lambda _g: [],
        weakly_connected_components=lambda g: [set(g.nodes)],
    )
    real_import = importlib.import_module

    def _with_mocks(name: str, package: str | None = None) -> Any:
        if name == "tree_sitter_language_pack":
            return fake_ts
        if name == "networkx":
            return fake_nx
        return real_import(name, package)

    monkeypatch.setattr(importlib, "import_module", _with_mocks)

    ontology = ArchitectureOntology(project_id="prj-nx", project_name="NativeNX")
    res = analyze_codebase_with_treesitter_networkx(
        artifacts=_polyglot_artifacts()[:2],
        ontology=ontology,
        root_system_id="sys-nativenx",
    )
    assert res["parser_backend"] == "tree_sitter"
    assert res["graph_backend"] == "networkx"
    assert res["node_count"] == 2
    assert res["community_count"] == 1


def test_native_ontology_plugin_supports_treesitter_networkx_and_hybrid() -> None:
    plugin = NativeGraphOntologyPlugin()
    ont = plugin.discover(
        project_id="prj-5",
        project_name="PolyglotApp",
        artifacts=_polyglot_artifacts(),
        config={
            "code_analyzer": "treesitter_networkx",
            "use_boundary_map_reduce": False,
            "enable_llm_enrichment": False,
        },
    )
    assert "networkx_code_graph" in ont.metadata
    assert ont.metadata["networkx_code_graph"]["node_count"] == 7

    ont_hybrid = plugin.discover(
        project_id="prj-6",
        project_name="HybridApp",
        artifacts=_polyglot_artifacts(),
        config={
            "code_analyzer": "hybrid",
            "use_boundary_map_reduce": False,
            "enable_llm_enrichment": False,
        },
    )
    assert "networkx_code_graph" in ont_hybrid.metadata
    schema = plugin.config_model.model_json_schema()
    assert schema["properties"]["code_analyzer"]["enum"] == [
        "static_ast",
        "treesitter_networkx",
        "hybrid",
    ]


def test_python_ast_extracts_openapi_endpoint_specs_and_symbols() -> None:
    from archsynth.plugins.analyzers.static_code import analyze_code_artifact
    from archsynth.utils.artifacts import build_architecture_artifacts

    api_source = '''"""Orders REST API."""
from fastapi import APIRouter, Depends

router = APIRouter(prefix="/api/v1/orders", tags=["orders"])

class OrderRequest:
    """Incoming order payload."""
    def validate(self) -> bool:
        """Validate payload."""
        return True

def helper(x: int) -> int:
    """Double x."""
    return x * 2

@router.post("/{order_id}", response_model=dict, status_code=201)
async def create_order(
    order_id: str,
    payload: OrderRequest,
    dry_run: bool = False,
    user: str = Depends(helper),
) -> dict:
    """Create a new order for the given ID."""
    return {"order_id": order_id}
'''
    ont = ArchitectureOntology(project_id="prj-api", project_name="Orders")
    analyze_code_artifact(
        IngestedArtifact(
            source_id="src-1",
            plugin_name="local_folder",
            artifact_type="code",
            title="backend/orders_api.py",
            content=api_source,
        ),
        ont,
        "sys-orders",
    )

    ifaces = [e for e in ont.entities if e.kind == OntologyEntityKind.INTERFACE]
    assert len(ifaces) == 1
    op = ifaces[0].attributes["openapi_operation"]
    assert op["method"] == "POST"
    assert op["path"] == "/api/v1/orders/{order_id}"
    assert op["operation_id"] == "create_order"
    assert "async def create_order(" in op["signature"]
    assert "Create a new order" in op["description"]
    param_locs = {p["name"]: p["in"] for p in op["parameters"]}
    assert param_locs["order_id"] == "path"
    assert param_locs["payload"] == "body"
    assert param_locs["dry_run"] == "query"
    assert param_locs["user"] == "dependency"

    bundle = build_architecture_artifacts(ont)
    iface_node = next(n for n in bundle["graph_nodes"] if n["kind"] == "interface")
    assert iface_node["parent_id"] is not None
    assert iface_node["metadata"]["openapi_operation"]["operation_id"] == "create_order"
    comp_node = next(n for n in bundle["graph_nodes"] if n["kind"] == "component")
    assert comp_node["metadata"]["symbols"]["classes"][0]["name"] == "OrderRequest"
