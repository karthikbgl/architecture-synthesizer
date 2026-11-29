"""Unit tests for Archify-compatible Docs-as-Code IR validation and diffing."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from archsynth.utils.serialization import validate_json_schema

pytestmark = pytest.mark.unit


def test_archify_ir_schema_and_evidence_integrity() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    schema_path = repo_root / ".archify" / "schema" / "archify-ir.schema.json"
    versions_path = repo_root / ".archify" / "versions.json"

    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    versions = json.loads(versions_path.read_text(encoding="utf-8"))
    latest = versions["latest"]
    snapshot = json.loads(
        (repo_root / ".archify" / "snapshots" / latest / "architecture.json").read_text(encoding="utf-8")
    )

    assert validate_json_schema(snapshot, schema) == []
    node_ids = {n["id"] for n in snapshot["nodes"]}
    for node in snapshot["nodes"]:
        for ev in node["evidence"]:
            assert (repo_root / ev["path"]).exists(), f"Missing evidence file: {ev['path']}"
    for edge in snapshot["edges"]:
        assert edge["from"] in node_ids
        assert edge["to"] in node_ids

    assert (repo_root / "README.md").exists()
    readme_html = (repo_root / "readme.html").read_text(encoding="utf-8")
    assert 'id="life-of-a-token"' in readme_html
    assert "LIFE_OF_A_TOKEN_DATA" in readme_html
    assert 'id="tokenFlowSvg"' in readme_html
