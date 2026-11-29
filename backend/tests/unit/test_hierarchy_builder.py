"""Unit tests for multi-repository and monorepo recursive code hierarchy parsing."""

from __future__ import annotations

import pytest

from archsynth.domain.models import IngestedArtifact
from archsynth.domain.ontology import ArchitectureOntology, OntologyEntityKind
from archsynth.plugins.analyzers.hierarchy_builder import build_recursive_code_hierarchy

pytestmark = pytest.mark.unit


def test_monorepo_builds_package_folder_module_endpoint_hierarchy() -> None:
    artifacts = [
        IngestedArtifact(
            source_id="src-mono",
            plugin_name="local_folder",
            artifact_type="code",
            title="services/billing/pyproject.toml",
            content='[project]\nname = "billing"\n',
            metadata={"source_label": "Commerce Monorepo"},
        ),
        IngestedArtifact(
            source_id="src-mono",
            plugin_name="local_folder",
            artifact_type="code",
            title="services/billing/src/api/charges.py",
            content=(
                '"""Billing API."""\n'
                "from fastapi import APIRouter\n"
                'router = APIRouter(prefix="/v1/charges")\n'
                '@router.post("")\n'
                "def create_charge(amount: int) -> dict:\n"
                '    """Charge a customer."""\n'
                "    return {'ok': True}\n"
            ),
            metadata={"source_label": "Commerce Monorepo"},
        ),
        IngestedArtifact(
            source_id="src-mono",
            plugin_name="local_folder",
            artifact_type="code",
            title="apps/web/package.json",
            content='{"name": "web"}',
            metadata={"source_label": "Commerce Monorepo"},
        ),
        IngestedArtifact(
            source_id="src-mono",
            plugin_name="local_folder",
            artifact_type="code",
            title="apps/web/src/routes/orders.ts",
            content="router.get('/api/orders', handler);\n",
            metadata={"source_label": "Commerce Monorepo"},
        ),
    ]

    ont = ArchitectureOntology(project_id="prj-mono", project_name="Commerce")
    summary = build_recursive_code_hierarchy(artifacts, ont, "sys-commerce")

    assert summary["repository_count"] == 1
    assert summary["package_count"] == 2
    assert summary["module_count"] == 2

    pkg_names = {e.name for e in ont.entities if e.attributes.get("hierarchy_level") == "package"}
    assert pkg_names == {"services/billing", "apps/web"}

    endpoints = [e for e in ont.entities if e.kind == OntologyEntityKind.INTERFACE]
    assert {e.name for e in endpoints} == {"POST /v1/charges", "GET /api/orders"}
    # Every endpoint is nested under its module (not flattened to root_system_id)
    assert all(e.parent_id and e.parent_id != "sys-commerce" for e in endpoints)


def test_multi_repository_creates_repository_containers_and_polyglot_endpoints() -> None:
    artifacts = [
        IngestedArtifact(
            source_id="src-repo-a",
            plugin_name="github",
            artifact_type="code",
            title="cmd/server/routes.go",
            content='r.GET("/health", healthHandler)\n',
            metadata={"source_label": "org/payments-go"},
        ),
        IngestedArtifact(
            source_id="src-repo-b",
            plugin_name="github",
            artifact_type="code",
            title="src/main/java/LedgerController.java",
            content='@PostMapping("/v1/ledger/post")\npublic void post() {}\n',
            metadata={"source_label": "org/ledger-java"},
        ),
    ]

    ont = ArchitectureOntology(project_id="prj-multi", project_name="Enterprise")
    summary = build_recursive_code_hierarchy(artifacts, ont, "sys-enterprise")

    assert summary["repository_count"] == 2
    assert summary["repositories"] == ["org/ledger-java", "org/payments-go"]

    repos = [e for e in ont.entities if e.attributes.get("hierarchy_level") == "repository"]
    assert {r.name for r in repos} == {"org/payments-go", "org/ledger-java"}
    assert all(r.parent_id == "sys-enterprise" for r in repos)

    endpoints = [e for e in ont.entities if e.kind == OntologyEntityKind.INTERFACE]
    assert {e.name for e in endpoints} == {"GET /health", "POST /v1/ledger/post"}


def test_nested_project_folder_aligns_frontend_and_backend_packages() -> None:
    """Projects like documind/{frontend,backend} detect both sibling packages even without manifests."""
    artifacts = [
        IngestedArtifact(
            source_id="src-documind",
            plugin_name="local_folder",
            artifact_type="code",
            title="documind/frontend/src/components/Viewer.tsx",
            content="export function Viewer() { return null; }\n",
            metadata={"source_label": "Documind"},
        ),
        IngestedArtifact(
            source_id="src-documind",
            plugin_name="local_folder",
            artifact_type="code",
            title="documind/backend/api/documents.py",
            content=(
                "from fastapi import APIRouter\n"
                'router = APIRouter(prefix="/documents")\n'
                '@router.get("")\n'
                "def list_documents() -> list:\n"
                "    return []\n"
            ),
            metadata={"source_label": "Documind"},
        ),
    ]

    ont = ArchitectureOntology(project_id="prj-documind", project_name="Documind")
    summary = build_recursive_code_hierarchy(artifacts, ont, "sys-documind")

    assert summary["package_count"] == 2
    pkg_names = {e.name for e in ont.entities if e.attributes.get("hierarchy_level") == "package"}
    assert pkg_names == {"documind/frontend", "documind/backend"}
    # Folders inside each package are preserved recursively
    folder_names = {e.name for e in ont.entities if e.attributes.get("hierarchy_level") == "folder"}
    assert {"components", "api"}.issubset(folder_names)
