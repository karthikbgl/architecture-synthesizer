"""Noise filtering, AST public-interface extraction, and non-code business/contract anchor parsing."""

from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Set, Tuple

import yaml

from archsynth.domain.models import IngestedArtifact
from archsynth.utils.extract_interfaces import (
    extract_multilang_interface_source,
    extract_python_interface_source,
)

NOISE_DIR_SEGMENTS: Set[str] = {
    "utils",
    "util",
    "helpers",
    "helper",
    "common",
    "tests",
    "test",
    "__tests__",
    "spec",
    "specs",
    "migrations",
    "alembic",
    "fixtures",
    "mocks",
    "__mocks__",
    "stubs",
    "vendor",
    "node_modules",
    ".venv",
    "venv",
    "dist",
    "build",
    "translations",
    "i18n",
    "locale",
    "locales",
}

NOISE_FILENAMES: Set[str] = {
    "conftest.py",
    "setup.py",
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "tsconfig.json",
    "vite.config.ts",
    "vite.config.js",
    "eslint.config.js",
    "jest.config.js",
    "babel.config.js",
    "__init__.py",
}

BOUNDARY_MARKERS: Set[str] = {
    "dockerfile",
    "package.json",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "go.mod",
    "pyproject.toml",
    "cargo.toml",
    "chart.yaml",
}

PUBLIC_INTERFACE_HINTS: Tuple[str, ...] = (
    "route",
    "router",
    "controller",
    "handler",
    "endpoint",
    "api/",
    "/api",
    "consumer",
    "producer",
    "event",
    "queue",
    "worker",
    "kafka",
    "schema",
    "model",
    "entities",
    "repository",
    "server",
    "main.",
    "app.",
)

ROUTE_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"@(?:app|router)\.(get|post|put|patch|delete)\(\s*['\"]([^'\"]+)['\"]", re.IGNORECASE),
    re.compile(r"(?:app|router)\.(get|post|put|patch|delete)\(\s*['\"]([^'\"]+)['\"]", re.IGNORECASE),
    re.compile(r"@(Get|Post|Put|Patch|Delete)Mapping\(\s*(?:value\s*=\s*)?['\"]([^'\"]+)['\"]"),
)
EVENT_PUB_RE = re.compile(
    r"(?:publish|produce|emit|send_event)\(\s*['\"]([A-Za-z0-9_.:/-]+)['\"]",
    re.IGNORECASE,
)
EVENT_SUB_RE = re.compile(
    r"(?:subscribe|consume|on_event|listen)\(\s*['\"]([A-Za-z0-9_.:/-]+)['\"]",
    re.IGNORECASE,
)
SQL_CREATE_RE = re.compile(
    r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[`\"\[]?([A-Za-z_][A-Za-z0-9_.]*)[`\"\]]?",
    re.IGNORECASE,
)
ORM_TABLE_RE = re.compile(r"__tablename__\s*=\s*['\"]([A-Za-z_][A-Za-z0-9_]*)['\"]")
PRISMA_MODEL_RE = re.compile(r"^\s*model\s+([A-Za-z_][A-Za-z0-9_]*)\s*\{", re.MULTILINE)
PROTO_SERVICE_RE = re.compile(r"^\s*service\s+([A-Za-z_][A-Za-z0-9_]*)", re.MULTILINE)
PROTO_RPC_RE = re.compile(r"^\s*rpc\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(", re.MULTILINE)
GQL_TYPE_RE = re.compile(r"^\s*type\s+(Query|Mutation|Subscription)\s*\{([^}]*)\}", re.MULTILINE)
TF_RESOURCE_RE = re.compile(r'resource\s+"([^"]+)"\s+"([^"]+)"')
CLIENT_CALL_RE = re.compile(r"""(?:fetch|axios\.\w+|httpx\.\w+|requests\.\w+)\(\s*[`'"]([^`'"]+)[`'"]""")
JS_IMPORT_RE = re.compile(r"""(?:import\s+.*?from\s+|require\(\s*)['"]([^'"]+)['"]""")
GO_IMPORT_RE = re.compile(r'^\s*"([^"]+)"\s*$', re.MULTILINE)
JAVA_IMPORT_RE = re.compile(r"^\s*import\s+([A-Za-z0-9_.]+);", re.MULTILINE)
JS_SIGNATURE_RE = re.compile(
    r"^\s*export\s+(?:default\s+)?(?:async\s+)?(class|interface|function|const)\s+([A-Za-z0-9_]+)",
    re.MULTILINE,
)
GO_JAVA_SIG_RE = re.compile(
    r"^\s*(?:public\s+(?:class|interface|record)\s+([A-Za-z0-9_]+)|func\s+(?:\([^)]+\)\s*)?([A-Z][A-Za-z0-9_]*)\s*\([^)]*\))",
    re.MULTILINE,
)


@dataclass
class StructuralFileDigest:
    """Compressed architectural representation of a single file (no function bodies)."""

    path: str
    role: str  # anchor_doc | api_contract | infra_manifest | public_interface | domain_code | noise
    artifact_type: str
    technology: str = ""
    summary_text: str = ""
    signatures: List[str] = field(default_factory=list)
    exposed_apis: List[str] = field(default_factory=list)
    consumed_apis: List[str] = field(default_factory=list)
    published_events: List[str] = field(default_factory=list)
    subscribed_events: List[str] = field(default_factory=list)
    owned_tables: List[str] = field(default_factory=list)
    imports: List[str] = field(default_factory=list)
    infra_dependencies: List[Tuple[str, str]] = field(default_factory=list)
    boundary_marker: str = ""
    interface_stub: str = ""
    original_chars: int = 0

    def to_compressed_prompt(self) -> str:
        """Render a compact, token-efficient summary snippet for Stage-1 LLM summarization."""
        lines = [f"[{self.role.upper()}] {self.path}"]
        if self.summary_text:
            lines.append(f"  Summary: {self.summary_text[:360]}")
        if self.exposed_apis:
            lines.append(f"  Exposed APIs: {', '.join(self.exposed_apis[:12])}")
        if self.consumed_apis:
            lines.append(f"  Consumed APIs: {', '.join(self.consumed_apis[:8])}")
        if self.published_events:
            lines.append(f"  Published Events: {', '.join(self.published_events[:8])}")
        if self.subscribed_events:
            lines.append(f"  Subscribed Events: {', '.join(self.subscribed_events[:8])}")
        if self.owned_tables:
            lines.append(f"  Data Entities: {', '.join(self.owned_tables[:10])}")
        if self.signatures:
            lines.append(f"  Public Signatures: {'; '.join(self.signatures[:12])}")
        if self.infra_dependencies:
            deps = [f"{s} -> {d}" for s, d in self.infra_dependencies[:8]]
            lines.append(f"  Infra Links: {', '.join(deps)}")
        if self.interface_stub:
            lines.append(f"  Interface Stub:\n{self.interface_stub[:900]}")
        return "\n".join(lines)


def _normalize_path(path: str) -> str:
    return path.replace("\\", "/").lstrip("./")


def is_noise_code_path(path: str) -> bool:
    """Return True if a path belongs to utility/glue/test/migration boilerplate."""
    norm = _normalize_path(path)
    lowered = norm.lower()
    parts = [p for p in lowered.split("/") if p]
    if not parts:
        return True
    basename = parts[-1]
    if basename in NOISE_FILENAMES:
        return True
    if any(seg in NOISE_DIR_SEGMENTS for seg in parts[:-1]):
        return True
    test_suffixes = (
        "_test.py",
        "_test.go",
        ".test.ts",
        ".test.tsx",
        ".test.js",
        ".spec.ts",
        ".spec.js",
        ".d.ts",
    )
    return basename.startswith("test_") or basename.endswith(test_suffixes)


def classify_artifact_role(path: str, artifact_type: str) -> str:
    """Classify an artifact into structural roles (prioritizing non-code anchors & contracts)."""
    norm = _normalize_path(path)
    lowered = norm.lower()
    basename = lowered.rsplit("/", 1)[-1]

    if artifact_type in {"conversation", "diagram", "wiki"}:
        return "anchor_doc"

    # Non-code business context anchors: READMEs & ADRs
    if basename.startswith("readme") or "/adr/" in f"/{lowered}" or lowered.startswith("docs/adr"):
        return "anchor_doc"
    if artifact_type == "document" and lowered.endswith(".md"):
        return "anchor_doc"

    # API specifications
    if basename.startswith(("openapi", "swagger", "asyncapi")) or lowered.endswith(
        (".proto", ".graphql", ".gql")
    ):
        return "api_contract"

    # Infrastructure & deployment boundary manifests
    if (
        basename in BOUNDARY_MARKERS
        or basename.startswith("docker-compose")
        or lowered.endswith(".tf")
        or "/k8s/" in f"/{lowered}"
        or "/helm/" in f"/{lowered}"
        or "/charts/" in f"/{lowered}"
        or basename in {"jenkinsfile", ".gitlab-ci.yml"}
    ):
        return "infra_manifest"

    # Filter implementation noise
    if is_noise_code_path(norm):
        return "noise"

    # Public interface / entry-point / schema code
    if lowered.endswith((".sql", ".prisma")) or any(hint in lowered for hint in PUBLIC_INTERFACE_HINTS):
        return "public_interface"

    return "domain_code"


def _extract_python_ast(digest: StructuralFileDigest, content: str) -> None:
    """Parse Python via AST to extract ONLY docstrings, signatures, unparsed stubs, routes, and imports."""
    digest.technology = "Python"
    digest.interface_stub = extract_python_interface_source(content, filename=digest.path)
    digest.exposed_apis.extend(f"{m.upper()} {p}" for m, p in ROUTE_PATTERNS[0].findall(content))
    digest.published_events.extend(EVENT_PUB_RE.findall(content))
    digest.subscribed_events.extend(EVENT_SUB_RE.findall(content))
    digest.owned_tables.extend(ORM_TABLE_RE.findall(content))
    digest.consumed_apis.extend(
        m[:64] for m in CLIENT_CALL_RE.findall(content) if m.startswith(("/", "http"))
    )

    try:
        tree = ast.parse(content)
    except SyntaxError:
        return

    mod_doc = ast.get_docstring(tree)
    if mod_doc:
        digest.summary_text = mod_doc.strip().splitlines()[0][:240]

    for node in tree.body:
        if isinstance(node, ast.Import):
            digest.imports.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            digest.imports.append(node.module)
        elif isinstance(node, ast.ClassDef):
            if node.name.startswith("_"):
                continue
            cls_doc = (ast.get_docstring(node) or "").splitlines()[0:1]
            methods = [
                f"{m.name}({', '.join(a.arg for a in m.args.args if a.arg != 'self')})"
                for m in node.body
                if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)) and not m.name.startswith("_")
            ][:5]
            sig = f"class {node.name}" + (f" [{', '.join(methods)}]" if methods else "")
            if cls_doc:
                sig += f" — {cls_doc[0][:80]}"
            digest.signatures.append(sig)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
            args = ", ".join(a.arg for a in node.args.args if a.arg != "self")
            fn_doc = (ast.get_docstring(node) or "").splitlines()[0:1]
            sig = f"def {node.name}({args})"
            if fn_doc:
                sig += f" — {fn_doc[0][:80]}"
            digest.signatures.append(sig)


def _extract_non_python_code(digest: StructuralFileDigest, content: str) -> None:
    """Extract public interfaces, routes, events, and imports from TS/JS/Go/Java/SQL."""
    lowered = digest.path.lower()
    if lowered.endswith(".sql"):
        digest.technology = "SQL"
        digest.owned_tables.extend(SQL_CREATE_RE.findall(content))
        return
    if lowered.endswith(".prisma"):
        digest.technology = "Prisma"
        digest.owned_tables.extend(PRISMA_MODEL_RE.findall(content))
        return

    for pat in ROUTE_PATTERNS:
        digest.exposed_apis.extend(f"{m.upper()} {p}" for m, p in pat.findall(content))
    digest.consumed_apis.extend(
        m[:64] for m in CLIENT_CALL_RE.findall(content) if m.startswith(("/", "http"))
    )
    digest.published_events.extend(EVENT_PUB_RE.findall(content))
    digest.subscribed_events.extend(EVENT_SUB_RE.findall(content))
    digest.owned_tables.extend(SQL_CREATE_RE.findall(content))

    if lowered.endswith((".ts", ".tsx", ".js", ".jsx")):
        ext = "." + lowered.rsplit(".", 1)[-1]
        digest.technology = "TypeScript / React" if lowered.endswith(".tsx") else "TypeScript / JavaScript"
        digest.interface_stub = extract_multilang_interface_source(content, ext)
        digest.imports.extend(JS_IMPORT_RE.findall(content))
        digest.signatures.extend(f"{kind} {name}" for kind, name in JS_SIGNATURE_RE.findall(content)[:12])
    elif lowered.endswith(".go"):
        digest.technology = "Go"
        digest.interface_stub = extract_multilang_interface_source(content, ".go")
        digest.imports.extend(GO_IMPORT_RE.findall(content))
        digest.signatures.extend(f"func {fn}" for _, fn in GO_JAVA_SIG_RE.findall(content)[:12] if fn)
    elif lowered.endswith(".java"):
        digest.technology = "Java"
        digest.interface_stub = extract_multilang_interface_source(content, ".java")
        digest.imports.extend(JAVA_IMPORT_RE.findall(content))
        digest.signatures.extend(f"class {cls}" for cls, _ in GO_JAVA_SIG_RE.findall(content)[:12] if cls)


def _extract_openapi_asyncapi(digest: StructuralFileDigest, parsed: Dict[str, Any]) -> None:
    raw_info = parsed.get("info")
    info: Dict[str, Any] = raw_info if isinstance(raw_info, dict) else {}
    if info.get("title") or info.get("description"):
        desc = str(info.get("description", ""))[:200]
        digest.summary_text = f"{info.get('title', '')}: {desc}".strip(": ")
    paths = parsed.get("paths")
    if isinstance(paths, dict):
        digest.technology = "OpenAPI / REST"
        for route, methods in list(paths.items())[:20]:
            if isinstance(methods, dict):
                http_methods = [
                    str(m).upper()
                    for m in methods
                    if str(m).lower() in {"get", "post", "put", "patch", "delete"}
                ]
                digest.exposed_apis.extend(f"{m} {route}" for m in http_methods)
    channels = parsed.get("channels")
    if isinstance(channels, dict):
        digest.technology = "AsyncAPI"
        for ch_name, ch_body in list(channels.items())[:15]:
            if isinstance(ch_body, dict) and "publish" in ch_body:
                digest.published_events.append(str(ch_name))
            else:
                digest.subscribed_events.append(str(ch_name))


def _extract_api_contract(digest: StructuralFileDigest, content: str) -> None:
    """Parse OpenAPI, AsyncAPI, Protocol Buffers (.proto), and GraphQL schemas."""
    lowered = digest.path.lower()
    if lowered.endswith(".proto"):
        digest.technology = "gRPC / Protobuf"
        digest.exposed_apis.extend(f"gRPC {r}" for r in PROTO_RPC_RE.findall(content)[:15])
        digest.signatures.extend(f"service {s}" for s in PROTO_SERVICE_RE.findall(content)[:8])
        return
    if lowered.endswith((".graphql", ".gql")):
        digest.technology = "GraphQL"
        for op_type, body in GQL_TYPE_RE.findall(content):
            fields = re.findall(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*(?:\(|:)", body, re.MULTILINE)
            digest.exposed_apis.extend(f"GraphQL {op_type}.{f}" for f in fields[:12])
        return

    try:
        parsed: Any = json.loads(content) if lowered.endswith(".json") else yaml.safe_load(content)
    except Exception:
        return
    if isinstance(parsed, dict):
        _extract_openapi_asyncapi(digest, parsed)


def _extract_terraform(digest: StructuralFileDigest, content: str) -> None:
    digest.technology = "Terraform IaC"
    for res_type, res_name in TF_RESOURCE_RE.findall(content):
        if any(k in res_type for k in ("db", "rds", "sql", "dynamo", "s3", "bucket", "redis", "mongo")):
            digest.owned_tables.append(f"{res_name} ({res_type})")
        elif any(k in res_type for k in ("sqs", "sns", "kafka", "pubsub", "event")):
            digest.published_events.append(f"{res_name} ({res_type})")


def _extract_package_manifest(digest: StructuralFileDigest, basename: str, content: str) -> bool:
    if basename == "package.json":
        try:
            data = json.loads(content)
            if isinstance(data, dict):
                deps = list((data.get("dependencies") or {}).keys())
                digest.technology = "React / TypeScript" if "react" in deps else "Node.js"
                digest.summary_text = str(data.get("description") or data.get("name") or "")
        except json.JSONDecodeError:
            pass
        return True
    if basename == "pyproject.toml":
        digest.technology = "FastAPI / Python" if "fastapi" in content.lower() else "Python"
        m = re.search(r'^\s*description\s*=\s*"([^"]+)"', content, re.MULTILINE)
        if m:
            digest.summary_text = m.group(1)
        return True
    if basename == "go.mod":
        digest.technology = "Go"
        m = re.search(r"^\s*module\s+([^\s]+)", content, re.MULTILINE)
        if m:
            digest.summary_text = f"Go module {m.group(1)}"
        return True
    if basename in {"pom.xml", "build.gradle", "build.gradle.kts"}:
        digest.technology = "Java / JVM"
        return True
    return False


def _extract_infra_manifest(digest: StructuralFileDigest, content: str) -> None:
    """Extract deployment boundaries, runtime images, DBs, and service-to-service network links."""
    lowered = digest.path.lower()
    basename = lowered.rsplit("/", 1)[-1]
    if basename in BOUNDARY_MARKERS:
        digest.boundary_marker = basename

    if _extract_package_manifest(digest, basename, content):
        return
    if basename == "dockerfile":
        imgs = re.findall(r"^\s*FROM\s+([^\s]+)", content, re.IGNORECASE | re.MULTILINE)
        digest.technology = f"Docker ({imgs[-1]})" if imgs else "Docker"
    elif lowered.endswith(".tf"):
        _extract_terraform(digest, content)
    elif basename.startswith("docker-compose") or lowered.endswith((".yml", ".yaml")):
        _extract_yaml_infra(digest, content)


def _extract_yaml_infra(digest: StructuralFileDigest, content: str) -> None:
    try:
        docs = [d for d in yaml.safe_load_all(content) if isinstance(d, dict)]
    except yaml.YAMLError:
        return
    for parsed in docs:
        services = parsed.get("services")
        if isinstance(services, dict):
            digest.technology = "Docker Compose"
            for svc_name, svc_cfg in services.items():
                if not isinstance(svc_cfg, dict):
                    continue
                img = str(svc_cfg.get("image", "")).lower()
                if any(db in img for db in ("postgres", "mysql", "redis", "mongo", "pgvector", "kafka")):
                    digest.owned_tables.append(str(svc_name))
                deps = svc_cfg.get("depends_on") or []
                dep_names = list(deps.keys()) if isinstance(deps, dict) else [str(d) for d in deps]
                for dep in dep_names:
                    digest.infra_dependencies.append((str(svc_name), str(dep)))
        if parsed.get("kind") in {"Deployment", "Service", "Ingress", "StatefulSet"}:
            digest.technology = "Kubernetes / Helm"
            raw_meta = parsed.get("metadata")
            meta: Dict[str, Any] = raw_meta if isinstance(raw_meta, dict) else {}
            if meta.get("name"):
                digest.signatures.append(f"k8s {parsed['kind']}/{meta['name']}")


def _extract_anchor_doc(digest: StructuralFileDigest, content: str) -> None:
    """Extract business purpose and ADR decisions from README.md and docs/adr/ files."""
    digest.technology = "Documentation"
    clean_lines: List[str] = []
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("![", "[![", "---", "```")):
            continue
        clean_lines.append(line.lstrip("# ").strip())
        if len(" ".join(clean_lines)) >= 320:
            break
    digest.summary_text = " ".join(clean_lines)[:340]


def extract_structural_digest(artifact: IngestedArtifact) -> StructuralFileDigest:
    """Classify and compress an ingested artifact into a noise-free structural digest."""
    norm_path = _normalize_path(artifact.title)
    role = classify_artifact_role(norm_path, artifact.artifact_type)
    digest = StructuralFileDigest(
        path=norm_path,
        role=role,
        artifact_type=artifact.artifact_type,
        original_chars=len(artifact.content),
    )
    if role == "noise":
        return digest

    if role == "anchor_doc":
        _extract_anchor_doc(digest, artifact.content)
    elif role == "api_contract":
        _extract_api_contract(digest, artifact.content)
    elif role == "infra_manifest":
        _extract_infra_manifest(digest, artifact.content)
    elif norm_path.lower().endswith(".py"):
        _extract_python_ast(digest, artifact.content)
    else:
        _extract_non_python_code(digest, artifact.content)

    # Deduplicate lists deterministically
    digest.exposed_apis = sorted(set(digest.exposed_apis))
    digest.consumed_apis = sorted(set(digest.consumed_apis))
    digest.published_events = sorted(set(digest.published_events))
    digest.subscribed_events = sorted(set(digest.subscribed_events))
    digest.owned_tables = sorted(set(digest.owned_tables))
    digest.imports = sorted(set(digest.imports))
    return digest
