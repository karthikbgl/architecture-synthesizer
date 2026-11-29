"""Deterministic Fact Manifest extractor (dependencies, SDKs, syntactic pattern tags, infra)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import yaml
from pydantic import BaseModel, Field

from archsynth.domain.models import IngestedArtifact
from archsynth.domain.ontology import (
    ArchitectureOntology,
    OntologyEntity,
    OntologyEntityKind,
    slugify_id,
)

KNOWN_INTEGRATION_PACKAGES: Dict[str, Tuple[str, OntologyEntityKind]] = {
    "stripe": ("Stripe", OntologyEntityKind.SYSTEM),
    "twilio": ("Twilio", OntologyEntityKind.SYSTEM),
    "auth0": ("Auth0", OntologyEntityKind.CONTROL),
    "okta": ("Okta", OntologyEntityKind.CONTROL),
    "datadog": ("Datadog", OntologyEntityKind.METRIC),
    "ddtrace": ("Datadog", OntologyEntityKind.METRIC),
    "snowflake": ("Snowflake", OntologyEntityKind.DATA_ASSET),
    "redis": ("Redis", OntologyEntityKind.DATA_ASSET),
    "ioredis": ("Redis", OntologyEntityKind.DATA_ASSET),
    "kafka": ("Kafka", OntologyEntityKind.DATA_ASSET),
    "confluent-kafka": ("Kafka", OntologyEntityKind.DATA_ASSET),
    "kafkajs": ("Kafka", OntologyEntityKind.DATA_ASSET),
    "pika": ("RabbitMQ", OntologyEntityKind.DATA_ASSET),
    "amqplib": ("RabbitMQ", OntologyEntityKind.DATA_ASSET),
    "psycopg": ("PostgreSQL", OntologyEntityKind.DATA_ASSET),
    "psycopg2": ("PostgreSQL", OntologyEntityKind.DATA_ASSET),
    "pg": ("PostgreSQL", OntologyEntityKind.DATA_ASSET),
    "pymongo": ("MongoDB", OntologyEntityKind.DATA_ASSET),
    "mongoose": ("MongoDB", OntologyEntityKind.DATA_ASSET),
    "elasticsearch": ("Elasticsearch", OntologyEntityKind.DATA_ASSET),
    "boto3": ("AWS SDK", OntologyEntityKind.SYSTEM),
    "openai": ("OpenAI", OntologyEntityKind.SYSTEM),
    "anthropic": ("Anthropic", OntologyEntityKind.SYSTEM),
}

PATTERN_RULES: List[Tuple[str, re.Pattern[str]]] = [
    (
        "resilience",
        re.compile(r"@(?:CircuitBreaker|retry|backoff)|tenacity\.retry|pybreaker|opossum"),
    ),
    (
        "plugin_loader",
        re.compile(r"importlib\.import_module|entry_points\(|ServiceLoader\.load"),
    ),
    (
        "outbound_http",
        re.compile(
            r"(?:fetch|axios\.(?:get|post|put|patch|delete)|httpx\.(?:get|post|put|patch|delete)|"
            r"requests\.(?:get|post|put|patch|delete))\(\s*['\"`]?([^'\"`)\s]+)"
        ),
    ),
    (
        "event_bus",
        re.compile(r"KafkaProducer|KafkaConsumer|BasicPublish|basic_publish|channel\.publish"),
    ),
]
TF_RESOURCE_RE = re.compile(r'resource\s+"([^"]+)"\s+"([^"]+)"')
GO_MOD_REQ_RE = re.compile(r"^\s*([a-zA-Z0-9._\-/]+)\s+v[0-9]", flags=re.MULTILINE)
PYPROJECT_DEP_RE = re.compile(r'"([A-Za-z0-9_.\-]+)(?:\[[^\]]+\])?(?:[><=!~][^"]*)?"')


class DependencyFact(BaseModel):
    """Verified dependency extracted from a manifest file."""

    name: str
    ecosystem: str
    source_file: str


class PatternTag(BaseModel):
    """Syntactic architectural pattern tag with exact file:line coordinates."""

    category: str
    match: str
    file_path: str
    line: int


class FactManifest(BaseModel):
    """Deterministic Stage-1 ground-truth manifest used to ground and verify LLM synthesis."""

    dependencies: List[DependencyFact] = Field(default_factory=list)
    commercial_sdks: List[str] = Field(default_factory=list)
    pattern_tags: List[PatternTag] = Field(default_factory=list)
    outbound_endpoints: List[Dict[str, Any]] = Field(default_factory=list)
    infra_services: List[str] = Field(default_factory=list)
    verified_files: List[str] = Field(default_factory=list)


def _extract_package_json_deps(title: str, content: str) -> List[DependencyFact]:
    try:
        data = json.loads(content)
    except Exception:
        return []
    deps: List[DependencyFact] = []
    for section in ("dependencies", "devDependencies"):
        block = data.get(section) or {}
        if isinstance(block, dict):
            deps.extend(DependencyFact(name=str(pkg), ecosystem="npm", source_file=title) for pkg in block)
    return deps


def _extract_manifest_dependencies(title: str, content: str) -> List[DependencyFact]:
    base = Path(title.replace("\\", "/")).name.lower()
    if base == "package.json":
        return _extract_package_json_deps(title, content)
    if base == "pyproject.toml":
        return [
            DependencyFact(name=pkg.lower(), ecosystem="pypi", source_file=title)
            for pkg in PYPROJECT_DEP_RE.findall(content)[:80]
        ]
    if base == "requirements.txt":
        return [
            DependencyFact(name=pkg, ecosystem="pypi", source_file=title)
            for raw in content.splitlines()
            if raw.strip() and not raw.strip().startswith("#")
            for pkg in [re.split(r"[=<>!~\[\s]", raw.strip(), maxsplit=1)[0].strip().lower()]
            if pkg
        ]
    if base == "go.mod":
        return [
            DependencyFact(name=mod.split("/")[-1].lower(), ecosystem="go", source_file=title)
            for mod in GO_MOD_REQ_RE.findall(content)[:80]
        ]
    return []


def _extract_infra_services(title: str, content: str) -> List[str]:
    lower = title.lower()
    services: List[str] = []
    if "docker-compose" in lower and lower.endswith((".yml", ".yaml")):
        try:
            data = yaml.safe_load(content)
            if isinstance(data, dict) and isinstance(data.get("services"), dict):
                for svc_name, svc_cfg in data["services"].items():
                    image = svc_cfg.get("image", "") if isinstance(svc_cfg, dict) else ""
                    services.append(f"{svc_name} ({image})" if image else str(svc_name))
        except Exception:
            return []
    elif lower.endswith(".tf"):
        for rtype, rname in TF_RESOURCE_RE.findall(content)[:40]:
            services.append(f"{rtype}.{rname}")
    return services


def _record_sdk_evidence(
    sdks_seen: Dict[str, Tuple[OntologyEntityKind, List[str]]],
    display_name: str,
    kind: OntologyEntityKind,
    title: str,
) -> None:
    bucket = sdks_seen.setdefault(display_name, (kind, []))
    if title not in bucket[1]:
        bucket[1].append(title)


def _scan_code_patterns(
    title: str,
    content: str,
    manifest: FactManifest,
    sdks_seen: Dict[str, Tuple[OntologyEntityKind, List[str]]],
) -> None:
    for lineno, line in enumerate(content.splitlines(), start=1):
        for category, regex in PATTERN_RULES:
            m = regex.search(line)
            if not m:
                continue
            manifest.pattern_tags.append(
                PatternTag(category=category, match=m.group(0)[:120], file_path=title, line=lineno)
            )
            if category == "outbound_http" and m.lastindex:
                manifest.outbound_endpoints.append(
                    {"source_file": title, "line": lineno, "target": m.group(1)}
                )
    low_content = content.lower()
    for pkg_kw, (display_name, kind) in KNOWN_INTEGRATION_PACKAGES.items():
        if re.search(rf"\b(?:import|from|require)\b[^\n]*\b{re.escape(pkg_kw)}\b", low_content):
            _record_sdk_evidence(sdks_seen, display_name, kind, title)


def _upsert_sdk_entities(
    sdks_seen: Dict[str, Tuple[OntologyEntityKind, List[str]]],
    ontology: ArchitectureOntology,
    root_system_id: str,
) -> None:
    for display_name, (kind, files) in sorted(sdks_seen.items()):
        existing = next(
            (e for e in ontology.entities if e.name.strip().lower() == display_name.lower()),
            None,
        )
        ontology.upsert_entity(
            OntologyEntity(
                id=existing.id if existing else slugify_id("tech", display_name),
                name=existing.name if existing else display_name,
                kind=existing.kind if existing else kind,
                technology=display_name,
                description=f"Verified code/dependency integration: {display_name}",
                parent_id=existing.parent_id if existing else root_system_id,
                provenance=files[:5],
                code_evidence=files[:5],
                confidence=0.95,
            )
        )


def build_fact_manifest(
    artifacts: Sequence[IngestedArtifact],
    ontology: ArchitectureOntology,
    root_system_id: str,
) -> FactManifest:
    """Scan manifests, IaC, and source files deterministically to produce a verified FactManifest."""
    manifest = FactManifest()
    seen_deps: set[Tuple[str, str]] = set()
    sdks_seen: Dict[str, Tuple[OntologyEntityKind, List[str]]] = {}
    verified_files: set[str] = set()

    for art in artifacts:
        title = art.title.replace("\\", "/").lstrip("./")
        if not title:
            continue
        verified_files.add(title)
        for dep in _extract_manifest_dependencies(title, art.content):
            key = (dep.name.lower(), dep.ecosystem)
            if key not in seen_deps:
                seen_deps.add(key)
                manifest.dependencies.append(dep)
            for pkg_kw, (display_name, kind) in KNOWN_INTEGRATION_PACKAGES.items():
                if pkg_kw == dep.name.lower() or dep.name.lower().startswith(f"{pkg_kw}-"):
                    _record_sdk_evidence(sdks_seen, display_name, kind, title)
        for svc in _extract_infra_services(title, art.content):
            if svc not in manifest.infra_services:
                manifest.infra_services.append(svc)
            for pkg_kw, (display_name, kind) in KNOWN_INTEGRATION_PACKAGES.items():
                if pkg_kw in svc.lower():
                    _record_sdk_evidence(sdks_seen, display_name, kind, title)
        if art.artifact_type == "code":
            _scan_code_patterns(title, art.content, manifest, sdks_seen)

    manifest.verified_files = sorted(verified_files)
    manifest.commercial_sdks = sorted(sdks_seen.keys())
    _upsert_sdk_entities(sdks_seen, ontology, root_system_id)
    return manifest
