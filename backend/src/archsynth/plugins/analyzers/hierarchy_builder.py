"""Recursive multi-repo & monorepo hierarchy builder (Repo -> Package -> Folder -> File -> API/Symbols)."""

from __future__ import annotations

import ast
import re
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
from archsynth.plugins.analyzers.cfg_builder import build_python_function_cfg
from archsynth.plugins.analyzers.static_code import _extract_python_symbols_and_endpoints
from archsynth.utils.boundary_extractor import is_noise_code_path

PACKAGE_MANIFEST_FILES: Set[str] = {
    "pyproject.toml",
    "setup.py",
    "package.json",
    "go.mod",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "cargo.toml",
    "dockerfile",
}
MONOREPO_CONTAINER_DIRS: Set[str] = {
    "services",
    "apps",
    "packages",
    "modules",
    "microservices",
    "libs",
    "backend",
    "frontend",
    "web",
    "api",
    "worker",
    "client",
    "server",
    "mobile",
    "cli",
    "infra",
}
WORKSPACE_PARENT_DIRS: Set[str] = {
    "services",
    "apps",
    "packages",
    "modules",
    "microservices",
    "libs",
}

TS_ROUTE_RE = re.compile(
    r"(?:app|router|fastify)\.(get|post|put|patch|delete)\(\s*['\"]([^'\"]+)['\"]",
    flags=re.IGNORECASE,
)
SPRING_ROUTE_RE = re.compile(
    r"@(Get|Post|Put|Patch|Delete)Mapping\(\s*(?:value\s*=\s*)?['\"]([^'\"]+)['\"]",
)
GO_ROUTE_RE = re.compile(
    r"\.(GET|POST|PUT|PATCH|DELETE|HandleFunc)\(\s*['\"]([^'\"]+)['\"]",
)
EXT_TECH: Dict[str, str] = {
    ".py": "Python",
    ".ts": "TypeScript",
    ".tsx": "React / TypeScript",
    ".js": "JavaScript",
    ".jsx": "React / JavaScript",
    ".go": "Go",
    ".java": "Java",
    ".rs": "Rust",
    ".sql": "SQL",
}


def _repo_key_for_artifact(artifact: IngestedArtifact) -> Tuple[str, str]:
    """Return ``(repo_slug_key, display_label)`` for multi-repo grouping."""
    label = str(artifact.metadata.get("source_label") or "").strip()
    if label:
        return slugify_id("repo", f"{artifact.source_id}-{label}"), label
    loc = (artifact.location or "").strip()
    if loc:
        parts = [p for p in loc.replace("\\", "/").split("/") if p]
        if len(parts) >= 2 and "github" in artifact.plugin_name:
            name = "/".join(parts[:2])
            return slugify_id("repo", f"{artifact.source_id}-{name}"), name
    return slugify_id("repo", artifact.source_id or "default"), artifact.source_id or "Repository"


def _detect_package_roots(code_artifacts: Sequence[IngestedArtifact]) -> Dict[str, Set[str]]:
    """Detect monorepo workspace/package root directories per repository key at any depth."""
    roots_by_repo: Dict[str, Set[str]] = {}
    for art in code_artifacts:
        repo_id, _ = _repo_key_for_artifact(art)
        clean = art.title.replace("\\", "/").lstrip("./")
        parts = [p for p in clean.split("/") if p and p not in {".", ".."}]
        if not parts:
            continue
        bucket = roots_by_repo.setdefault(repo_id, set())
        if parts[-1].lower() in PACKAGE_MANIFEST_FILES and len(parts) >= 2:
            bucket.add("/".join(parts[:-1]))
            continue
        for idx, seg in enumerate(parts[:-1]):
            low = seg.lower()
            if low in WORKSPACE_PARENT_DIRS and idx + 2 < len(parts):
                bucket.add("/".join(parts[: idx + 2]))
                break
            if low in MONOREPO_CONTAINER_DIRS and low not in WORKSPACE_PARENT_DIRS:
                bucket.add("/".join(parts[: idx + 1]))
                break
    return roots_by_repo


def _match_package_root(rel_path: str, pkg_roots: Set[str]) -> Optional[str]:
    """Return the deepest matching monorepo package root for ``rel_path``."""
    best: Optional[str] = None
    for root in pkg_roots:
        if rel_path.startswith(f"{root}/") and (best is None or len(root) > len(best)):
            best = root
    return best


def _extract_non_python_endpoints(title: str, content: str) -> List[Dict[str, Any]]:
    """Extract REST endpoints from TypeScript/JS, Java Spring, or Go source files."""
    lower = title.lower()
    matches: List[Tuple[str, str]] = []
    if lower.endswith((".ts", ".tsx", ".js", ".jsx")):
        matches = [(m.upper(), p) for m, p in TS_ROUTE_RE.findall(content)]
    elif lower.endswith(".java"):
        matches = [(m.upper(), p) for m, p in SPRING_ROUTE_RE.findall(content)]
    elif lower.endswith(".go"):
        matches = [("GET" if m == "HandleFunc" else m.upper(), p) for m, p in GO_ROUTE_RE.findall(content)]

    endpoints: List[Dict[str, Any]] = []
    for method, route in matches[:30]:
        endpoints.append(
            {
                "method": method,
                "path": route,
                "operation_id": slugify_id("op", f"{method}-{route}"),
                "signature": f"{method} {route}",
                "description": f"HTTP {method} endpoint at {route} (parsed from {Path(title).name})",
                "parameters": [],
                "response_model": "JSON",
                "status_code": "201" if method == "POST" else "200",
                "tags": [Path(title).stem],
            }
        )
    return endpoints


def _ensure_hierarchy_node(
    ontology: ArchitectureOntology,
    node_id: str,
    name: str,
    kind: OntologyEntityKind,
    parent_id: str,
    technology: str,
    level: str,
    provenance: str,
) -> None:
    ontology.upsert_entity(
        OntologyEntity(
            id=node_id,
            name=name,
            kind=kind,
            technology=technology,
            parent_id=parent_id,
            provenance=[provenance],
            code_evidence=[provenance],
            confidence=0.92,
            attributes={"hierarchy_level": level},
        )
    )
    ontology.upsert_relation(
        OntologyRelation(
            id=f"rel-{node_id}-partof-{parent_id}",
            source_id=node_id,
            target_id=parent_id,
            predicate=RelationPredicate.PART_OF,
            provenance=[provenance],
        )
    )


def _upsert_module_and_endpoints(
    art: IngestedArtifact,
    clean_path: str,
    parent_id: str,
    repo_label: str,
    pkg_root: Optional[str],
    ontology: ArchitectureOntology,
) -> None:
    ext = Path(clean_path).suffix.lower()
    if ext not in EXT_TECH:
        return

    mod_id = slugify_id("comp", f"{repo_label}-{clean_path}".replace("/", "-").replace(".", "-"))
    endpoints: List[Dict[str, Any]] = []
    classes: List[Dict[str, Any]] = []
    functions: List[Dict[str, Any]] = []
    doc_summary = ""

    cfg_metrics: Dict[str, Any] = {}
    if ext == ".py":
        try:
            tree = ast.parse(art.content)
            endpoints, classes, functions = _extract_python_symbols_and_endpoints(tree)
            raw_doc = ast.get_docstring(tree)
            doc_summary = raw_doc.splitlines()[0] if raw_doc else ""
            cfg = build_python_function_cfg(art.content, entity_id=mod_id, source_path=clean_path)
            cfg_metrics = {
                "cyclomatic_complexity": cfg.cyclomatic_complexity,
                "branch_count": cfg.branch_count,
                "loop_count": cfg.loop_count,
                "exception_handlers": cfg.exception_handlers,
                "io_in_loop_warnings": cfg.io_in_loop_warnings[:5],
            }
        except SyntaxError:
            endpoints = []
    else:
        endpoints = _extract_non_python_endpoints(clean_path, art.content)

    ontology.upsert_entity(
        OntologyEntity(
            id=mod_id,
            name=Path(clean_path).name,
            kind=OntologyEntityKind.COMPONENT,
            technology=EXT_TECH[ext],
            description=doc_summary or clean_path,
            parent_id=parent_id,
            provenance=[clean_path],
            code_evidence=[clean_path],
            confidence=0.92,
            attributes={
                "hierarchy_level": "module",
                "repository": repo_label,
                "package": pkg_root or "",
                "path": clean_path,
                "symbols": {"classes": classes, "functions": functions},
                "endpoint_count": len(endpoints),
                "cfg_metrics": cfg_metrics,
            },
        )
    )
    ontology.upsert_relation(
        OntologyRelation(
            id=f"rel-{mod_id}-partof-{parent_id}",
            source_id=mod_id,
            target_id=parent_id,
            predicate=RelationPredicate.PART_OF,
            provenance=[clean_path],
        )
    )

    for ep in endpoints:
        iface_id = slugify_id("iface", f"{repo_label}-{ep['method']}-{ep['path']}")
        ontology.upsert_entity(
            OntologyEntity(
                id=iface_id,
                name=f"{ep['method']} {ep['path']}",
                kind=OntologyEntityKind.INTERFACE,
                technology="HTTP/REST",
                description=str(ep["description"]),
                parent_id=mod_id,
                provenance=[f"{clean_path}:{ep.get('line', 1)}"],
                code_evidence=[f"{clean_path}:{ep.get('line', 1)}"],
                confidence=0.95,
                attributes={
                    "hierarchy_level": "endpoint",
                    "repository": repo_label,
                    "package": pkg_root or "",
                    "openapi_operation": ep,
                },
            )
        )
        ontology.upsert_relation(
            OntologyRelation(
                id=f"rel-{mod_id}-exposes-{iface_id}",
                source_id=mod_id,
                target_id=iface_id,
                predicate=RelationPredicate.EXPOSES,
                protocol="HTTPS",
                provenance=[clean_path],
            )
        )


def build_recursive_code_hierarchy(
    artifacts: Sequence[IngestedArtifact],
    ontology: ArchitectureOntology,
    root_system_id: str,
) -> Dict[str, Any]:
    """Recursively parse single-repo, monorepo, or multi-repo code artifacts into nested ontology nodes."""
    code_artifacts = [a for a in artifacts if a.artifact_type == "code" and not is_noise_code_path(a.title)]
    if not code_artifacts:
        return {"repository_count": 0, "package_count": 0, "module_count": 0}

    repo_keys: Dict[str, str] = {}
    for art in code_artifacts:
        rk, rl = _repo_key_for_artifact(art)
        repo_keys[rk] = rl

    multi_repo = len(repo_keys) > 1
    pkg_roots_by_repo = _detect_package_roots(code_artifacts)
    packages_seen: Set[str] = set()
    module_count = 0

    for art in code_artifacts:
        repo_id, repo_label = _repo_key_for_artifact(art)
        clean_path = art.title.replace("\\", "/").lstrip("./")
        parts = [p for p in clean_path.split("/") if p and p not in {".", ".."}]
        if not parts:
            continue

        parent_id = root_system_id
        if multi_repo:
            _ensure_hierarchy_node(
                ontology=ontology,
                node_id=repo_id,
                name=repo_label,
                kind=OntologyEntityKind.CONTAINER,
                parent_id=root_system_id,
                technology=f"Repository ({art.plugin_name})",
                level="repository",
                provenance=clean_path,
            )
            parent_id = repo_id

        pkg_root = _match_package_root(clean_path, pkg_roots_by_repo.get(repo_id, set()))
        remainder_parts = parts[:-1]
        if pkg_root:
            pkg_id = slugify_id("pkg", f"{repo_id}-{pkg_root}")
            packages_seen.add(pkg_id)
            _ensure_hierarchy_node(
                ontology=ontology,
                node_id=pkg_id,
                name=pkg_root,
                kind=OntologyEntityKind.CONTAINER,
                parent_id=parent_id,
                technology="Workspace / Service Package",
                level="package",
                provenance=clean_path,
            )
            parent_id = pkg_id
            rel_after_pkg = clean_path[len(pkg_root) + 1 :]
            remainder_parts = [p for p in rel_after_pkg.split("/")[:-1] if p]

        # Build real nested folder hierarchy (up to 4 levels deep, skipping pure 'src'/'lib' wrapper)
        meaningful_dirs = [d for d in remainder_parts if d not in {"src", "lib"}][:4]
        for dir_seg in meaningful_dirs:
            folder_id = slugify_id("dir", f"{parent_id}-{dir_seg}")
            _ensure_hierarchy_node(
                ontology=ontology,
                node_id=folder_id,
                name=dir_seg,
                kind=OntologyEntityKind.DOMAIN,
                parent_id=parent_id,
                technology="Folder",
                level="folder",
                provenance=clean_path,
            )
            parent_id = folder_id

        if Path(clean_path).suffix.lower() in EXT_TECH:
            _upsert_module_and_endpoints(art, clean_path, parent_id, repo_label, pkg_root, ontology)
            module_count += 1

    return {
        "repository_count": len(repo_keys),
        "repositories": sorted(repo_keys.values()),
        "package_count": len(packages_seen),
        "module_count": module_count,
    }
