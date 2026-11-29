"""Unit tests for all 7 source plugins and deterministic code/doc/SQL/IaC analyzers."""

from __future__ import annotations

import base64
import io
import zipfile
from pathlib import Path

import httpx
import pytest
from docx import Document as DocxDocument

from archsynth.domain.models import ChatMessageRecord, IngestedArtifact
from archsynth.domain.ontology import ArchitectureOntology, OntologyEntityKind
from archsynth.plugins.analyzers.static_code import analyze_code_artifact
from archsynth.plugins.analyzers.static_doc import analyze_text_artifact
from archsynth.plugins.sources.confluence import ConfluenceSourcePlugin, strip_confluence_html
from archsynth.plugins.sources.conversational import ConversationalSourcePlugin
from archsynth.plugins.sources.diagram import DiagramSourcePlugin
from archsynth.plugins.sources.document import DocumentSourcePlugin
from archsynth.plugins.sources.github import GitHubSourcePlugin
from archsynth.plugins.sources.gitlab import GitLabSourcePlugin
from archsynth.plugins.sources.local_folder import LocalFolderSourcePlugin
from archsynth.utils.http import SafeHttpClient
from archsynth.utils.read_profile import build_read_profile, infer_read_method, normalize_read_channel

pytestmark = pytest.mark.unit


def test_conversational_and_local_folder_sources(tmp_path: Path) -> None:
    conv = ConversationalSourcePlugin()
    msgs = [
        ChatMessageRecord(id="m1", project_id="p1", sender="user", content="Customer calls Order API"),
        ChatMessageRecord(id="m2", project_id="p1", sender="assistant", content="Noted"),
    ]
    arts = conv.ingest(
        "s1",
        {"include_assistant_messages": True, "inline_notes": ["Uses JWT"]},
        {"chat_messages": msgs},
    )
    assert len(arts) == 1
    assert "Customer calls Order API" in arts[0].content
    assert "Uses JWT" in arts[0].content
    assert conv.ingest("s1", {}, {}) == []

    # Populate sample repo folder
    (tmp_path / "app.py").write_text(
        "import sqlalchemy\n@router.get('/orders')\ndef list_orders():\n    return []\n",
        encoding="utf-8",
    )
    (tmp_path / "package.json").write_text(
        '{"name": "web-ui", "dependencies": {"react": "^19.0.0"}}',
        encoding="utf-8",
    )
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "orders-api"\ndependencies = ["fastapi"]\n',
        encoding="utf-8",
    )
    (tmp_path / "docker-compose.yml").write_text(
        "services:\n  api:\n    image: python:3.12\n    depends_on:\n"
        "      - postgres\n  postgres:\n    image: postgres:16\n",
        encoding="utf-8",
    )
    (tmp_path / "schema.sql").write_text(
        "CREATE TABLE customer_orders (id INT PRIMARY KEY);\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text("# Orders\n", encoding="utf-8")

    local_plugin = LocalFolderSourcePlugin()
    repo_arts = local_plugin.ingest("s2", {"path": str(tmp_path)}, {"allowed_local_roots": [tmp_path]})
    assert len(repo_arts) == 6

    ont = ArchitectureOntology(project_id="p1", project_name="Orders")
    for art in repo_arts:
        if art.artifact_type == "code":
            analyze_code_artifact(art, ont, "sys-orders")
    kinds = {e.kind for e in ont.entities}
    assert OntologyEntityKind.CONTAINER in kinds
    assert OntologyEntityKind.COMPONENT in kinds
    assert OntologyEntityKind.DATA_ASSET in kinds
    assert OntologyEntityKind.INTERFACE in kinds
    assert any(t.term == "Customer Orders" for t in ont.business_terms)


def test_github_gitlab_and_confluence_connectors() -> None:
    encoded_py = base64.b64encode(b"import redis\n").decode("ascii")

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.github.com/repos/org/demo/git/trees" in url:
            return httpx.Response(
                200,
                json={"tree": [{"type": "blob", "path": "service.py"}, {"type": "tree", "path": "dir"}]},
            )
        if "api.github.com/repos/org/demo/contents/service.py" in url:
            return httpx.Response(200, json={"encoding": "base64", "content": encoded_py})
        if "gitlab.com/api/v4/projects/" in url and "/repository/tree" in url:
            return httpx.Response(200, json=[{"type": "blob", "path": "README.md"}])
        if "gitlab.com/api/v4/projects/" in url and "/raw" in url:
            return httpx.Response(200, text="Checkout Service uses Payment Gateway")
        if "confluence.example.com/rest/api/content/123" in url:
            return httpx.Response(
                200,
                json={
                    "id": "123",
                    "title": "System Design",
                    "body": {"storage": {"value": "<h1>Arch</h1><p>Admin uses Portal &amp; API</p>"}},
                },
            )
        if "confluence.example.com/rest/api/content?" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "456",
                            "title": "Glossary",
                            "body": {"storage": {"value": "<p>**GMV**: Gross Merchandise Value</p>"}},
                        }
                    ]
                },
            )
        return httpx.Response(404)

    http_client = SafeHttpClient(allow_private=True, transport=httpx.MockTransport(handler))

    gh = GitHubSourcePlugin().ingest(
        "s-gh",
        {"owner": "org", "repo": "demo", "access_token": "tok"},
        {"http_client": http_client},
    )
    assert len(gh) == 1
    assert "redis" in gh[0].content

    gl = GitLabSourcePlugin().ingest(
        "s-gl",
        {"project_path": "https://gitlab.com/org/demo.git", "access_token": "tok"},
        {"http_client": http_client},
    )
    assert len(gl) == 1
    assert "Checkout Service" in gl[0].content

    cf_pages = ConfluenceSourcePlugin().ingest(
        "s-cf1",
        {
            "base_url": "https://confluence.example.com",
            "page_ids": ["123"],
            "email": "a@b.com",
            "api_token": "tok",
        },
        {"http_client": http_client},
    )
    assert len(cf_pages) == 1
    assert "Admin uses Portal & API" in cf_pages[0].content

    cf_space = ConfluenceSourcePlugin().ingest(
        "s-cf2",
        {"base_url": "https://confluence.example.com", "space_key": "ARCH", "api_token": "tok"},
        {"http_client": http_client},
    )
    assert len(cf_space) == 1
    assert "Gross Merchandise Value" in cf_space[0].content
    assert "Line 1" in strip_confluence_html("<p>Line 1</p><p>Line 2</p>")


def test_github_url_normalization_and_default_branch_fallback() -> None:
    encoded_py = base64.b64encode(b"import redis\n").decode("ascii")

    def fallback_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/repos/HKUDS/CLI-Anything/git/trees/main?recursive=1"):
            return httpx.Response(404)
        if url.endswith("/repos/HKUDS/CLI-Anything"):
            return httpx.Response(200, json={"default_branch": "master"})
        if url.endswith("/repos/HKUDS/CLI-Anything/git/trees/master?recursive=1"):
            return httpx.Response(200, json={"tree": [{"type": "blob", "path": "service.py"}]})
        if "/repos/HKUDS/CLI-Anything/contents/service.py" in url:
            return httpx.Response(200, json={"encoding": "base64", "content": encoded_py})
        return httpx.Response(404)

    fb_client = SafeHttpClient(allow_private=True, transport=httpx.MockTransport(fallback_handler))
    schema_props = GitHubSourcePlugin().config_model.model_json_schema()["properties"]
    assert "owner" not in schema_props
    assert "repo" in schema_props

    gh_url = GitHubSourcePlugin().ingest(
        "s-gh-url",
        {
            "repo": "https://github.com/HKUDS/CLI-Anything.git",
            "api_base_url": "",
            "branch": "",
        },
        {"http_client": fb_client},
    )
    assert len(gh_url) == 1
    assert gh_url[0].metadata["branch"] == "master"

    with pytest.raises(ValueError, match="Repository must be a GitHub URL"):
        GitHubSourcePlugin().config_model.model_validate({"repo": "missing-owner-repo"})


def test_github_raw_and_rate_limit_zip_fallback() -> None:
    # 1. Public GitHub prefers raw.githubusercontent.com and prioritizes root over translations
    def raw_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "/git/trees/main" in url:
            return httpx.Response(
                200,
                json={
                    "tree": [
                        {"type": "blob", "path": "translations/README-nl.md"},
                        {"type": "blob", "path": "README.md"},
                    ]
                },
            )
        if "raw.githubusercontent.com/jwasham/coding-interview-university/main/README.md" in url:
            return httpx.Response(200, text="# Coding Interview University\nStudy plan.")
        return httpx.Response(404)

    raw_client = SafeHttpClient(allow_private=True, transport=httpx.MockTransport(raw_handler))
    raw_arts = GitHubSourcePlugin().ingest(
        "s-gh-raw",
        {"owner": "jwasham", "repo": "coding-interview-university", "max_files": 1},
        {"http_client": raw_client},
    )
    assert len(raw_arts) == 1
    assert raw_arts[0].title == "README.md"
    assert "Study plan" in raw_arts[0].content

    # 2. When api.github.com returns HTTP 403 rate limit, falls back to codeload.github.com zip archive
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("coding-interview-university-main/translations/README-nl.md", "# Dutch")
        zf.writestr("coding-interview-university-main/README.md", "# Main Study Guide")
        zf.writestr("coding-interview-university-main/app.py", "import fastapi\n")
    zip_bytes = buf.getvalue()

    def rate_limit_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.github.com" in url:
            return httpx.Response(
                403,
                headers={"X-RateLimit-Remaining": "0"},
                json={"message": "API rate limit exceeded"},
            )
        if "codeload.github.com/jwasham/coding-interview-university/zip/refs/heads/main" in url:
            return httpx.Response(200, content=zip_bytes)
        return httpx.Response(404)

    rl_client = SafeHttpClient(allow_private=True, transport=httpx.MockTransport(rate_limit_handler))
    zip_arts = GitHubSourcePlugin().ingest(
        "s-gh-zip",
        {"owner": "jwasham", "repo": "coding-interview-university", "max_files": 2},
        {"http_client": rl_client},
    )
    assert [a.title for a in zip_arts] == ["README.md", "app.py"]
    assert zip_arts[0].artifact_type == "document"
    assert zip_arts[0].metadata["read_method"] == "github_zip_archive"
    assert zip_arts[1].artifact_type == "code"

    # 3. When both api.github.com (403) and codeload zip fail, probes common root raw files
    def root_raw_fallback_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.github.com" in url:
            return httpx.Response(403, json={"message": "API rate limit exceeded"})
        if "codeload.github.com" in url:
            return httpx.Response(504)
        if "raw.githubusercontent.com/thunderbird/thunderbird-website/master/README.md" in url:
            return httpx.Response(200, text="# Thunderbird Website\n## Architecture\nStatic site.")
        return httpx.Response(404)

    root_client = SafeHttpClient(allow_private=True, transport=httpx.MockTransport(root_raw_fallback_handler))
    root_arts = GitHubSourcePlugin().ingest(
        "s-gh-root",
        {"owner": "thunderbird", "repo": "thunderbird-website", "branch": "main"},
        {"http_client": root_client},
    )
    assert len(root_arts) == 1
    assert root_arts[0].title == "README.md"
    assert root_arts[0].metadata["branch"] == "master"
    assert root_arts[0].metadata["read_method"] == "github_raw"


def test_github_full_repo_unlimited_zip_ingest() -> None:
    # Default max_files=0 reads entire repo (>15 files) in a single zipball request
    big_buf = io.BytesIO()
    with zipfile.ZipFile(big_buf, "w") as zf:
        for i in range(20):
            zf.writestr(f"fullrepo-main/src/mod_{i}.py", f"def fn_{i}(): pass\n")
    big_zip = big_buf.getvalue()

    def big_repo_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "/git/trees/main" in url:
            return httpx.Response(
                200,
                json={"tree": [{"type": "blob", "path": f"src/mod_{i}.py"} for i in range(20)]},
            )
        if "codeload.github.com/org/fullrepo/zip/refs/heads/main" in url:
            return httpx.Response(200, content=big_zip)
        return httpx.Response(404)

    big_client = SafeHttpClient(allow_private=True, transport=httpx.MockTransport(big_repo_handler))
    all_arts = GitHubSourcePlugin().ingest(
        "s-gh-all",
        {"owner": "org", "repo": "fullrepo"},
        {"http_client": big_client},
    )
    assert len(all_arts) == 20
    assert all(a.metadata["read_method"] == "github_zip_archive" for a in all_arts)


def test_read_profile_and_expanded_code_doc_analyzers() -> None:
    tsx_art = IngestedArtifact(
        source_id="s1",
        plugin_name="github",
        artifact_type="code",
        title="src/Checkout.tsx",
        content="export const go = () => fetch('/api/v1/orders');",
        metadata={"read_method": "github_raw"},
    )
    go_art = IngestedArtifact(
        source_id="s1",
        plugin_name="local_folder",
        artifact_type="code",
        title="cmd/server.go",
        content="package main\nfunc main() {}",
    )
    docker_art = IngestedArtifact(
        source_id="s1",
        plugin_name="local_folder",
        artifact_type="code",
        title="Dockerfile",
        content="FROM python:3.12-slim\nCMD ['uvicorn']",
    )
    doc_art = IngestedArtifact(
        source_id="s2",
        plugin_name="document",
        artifact_type="document",
        title="README.md",
        content=(
            "## System Design\nUses PostgreSQL and Redis.\n"
            "## Table of Contents\nSkip me.\n"
            "## Payment Gateway\nHandles card billing over GraphQL.\n"
        ),
    )

    ont = ArchitectureOntology(project_id="p-read", project_name="ReadDriven")
    for art in (tsx_art, go_art, docker_art):
        analyze_code_artifact(art, ont, "sys-readdriven")
    analyze_text_artifact(doc_art, ont, "sys-readdriven")

    names = {e.name for e in ont.entities}
    assert "src/Checkout.tsx" in names
    assert "cmd/server.go" in names
    assert "Dockerfile" in names
    assert "System Design" in names
    assert "Payment Gateway" in names
    assert "PostgreSQL" in names
    assert "Table of Contents" not in names

    assert normalize_read_channel("wiki") == "document"
    assert normalize_read_channel("schema") == "code"
    assert infer_read_method(tsx_art) == "github_raw"
    assert infer_read_method(go_art) == "local_filesystem"
    assert infer_read_method(doc_art) == "markdown_parser"

    code_profile = build_read_profile([tsx_art, go_art, docker_art])
    assert code_profile["dominant_channel"] == "code"
    assert code_profile["recommended_output_target"] == "c4"

    doc_profile = build_read_profile([doc_art])
    assert doc_profile["dominant_channel"] == "document"
    assert doc_profile["recommended_output_target"] == "calm"

    hybrid_profile = build_read_profile([tsx_art, doc_art])
    assert hybrid_profile["dominant_channel"] == "hybrid"
    assert hybrid_profile["recommended_output_target"] == "calm"

    empty_profile = build_read_profile([])
    assert empty_profile["dominant_channel"] == "none"

    # Ensure CI plumbing .yml files are ignored by GitHub connector
    from archsynth.plugins.sources.github import _is_architecture_relevant

    assert not _is_architecture_relevant(".github/workflows/ci.yml")
    assert not _is_architecture_relevant("package-lock.json")
    assert _is_architecture_relevant("docker-compose.yml")
    assert _is_architecture_relevant("README.md")


def test_document_diagram_sources_and_doc_analyzer(tmp_path: Path) -> None:
    docx_path = tmp_path / "arch.docx"
    doc = DocxDocument()
    doc.add_paragraph("Customer calls Billing Service")
    tbl = doc.add_table(rows=1, cols=2)
    tbl.cell(0, 0).text = "Billing Service"
    tbl.cell(0, 1).text = "Postgres Database"
    doc.save(str(docx_path))

    doc_plugin = DocumentSourcePlugin()
    docx_arts = doc_plugin.ingest("s-doc", {"file_path": str(docx_path)}, {"allowed_local_roots": [tmp_path]})
    assert len(docx_arts) == 1
    assert "Customer calls Billing Service" in docx_arts[0].content
    assert "Postgres Database" in docx_arts[0].content

    inline_doc = doc_plugin.ingest(
        "s-doc2",
        {
            "inline_content": "**Active Account**: Verified customer account\n"
            "Billing Service persists in Ledger Database using TLS and RBAC.\n"
            "WebApp --> Billing Service",
            "title": "Spec",
        },
    )
    ont = ArchitectureOntology(project_id="p1", project_name="Billing")
    analyze_text_artifact(inline_doc[0], ont, "sys-billing")
    assert any(t.term == "Active Account" for t in ont.business_terms)
    assert any(e.kind == OntologyEntityKind.CONTROL for e in ont.entities)
    assert len(ont.relations) >= 2

    # Diagram plugin: SVG, XXE-guarded SVG, Mermaid, PNG binary
    svg_path = tmp_path / "arch.svg"
    svg_path.write_text("<svg><title>Flow</title><text>Gateway</text></svg>", encoding="utf-8")
    mmd_path = tmp_path / "flow.mmd"
    mmd_path.write_text("API --> Postgres", encoding="utf-8")
    png_path = tmp_path / "diagram.png"
    png_path.write_bytes(b"\x89PNG\r\n\x1a\nfakedata")

    diag = DiagramSourcePlugin()
    svg_art = diag.ingest("d1", {"file_path": str(svg_path)}, {"allowed_local_roots": [tmp_path]})
    assert "Gateway" in svg_art[0].content
    mmd_art = diag.ingest("d2", {"file_path": str(mmd_path)}, {"allowed_local_roots": [tmp_path]})
    assert "API --> Postgres" in mmd_art[0].content
    png_art = diag.ingest(
        "d3",
        {"file_path": str(png_path), "caption": "High-level diagram"},
        {"allowed_local_roots": [tmp_path]},
    )
    assert png_art[0].metadata["image_base64"]

    xxe_svg = '<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><svg><text>SafeLabel</text></svg>'
    inline_diag = diag.ingest("d4", {"inline_diagram": xxe_svg})
    assert "SafeLabel" in inline_diag[0].content
    assert diag.ingest("d5", {}) == []
    assert doc_plugin.ingest("d6", {}) == []
