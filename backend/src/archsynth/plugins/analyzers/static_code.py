"""Deterministic static code, manifest, SQL schema, and IaC architecture extractor."""

from __future__ import annotations

import ast
import json
import re
from typing import Any, Dict, List, Optional, Tuple

import yaml

from archsynth.domain.models import IngestedArtifact
from archsynth.domain.ontology import (
    ArchitectureOntology,
    BusinessTerm,
    OntologyEntity,
    OntologyEntityKind,
    OntologyRelation,
    RelationPredicate,
    slugify_id,
)

SQL_TABLE_RE = re.compile(
    r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[`\"\[]?([A-Za-z_][A-Za-z0-9_.]*)[`\"\]]?",
    flags=re.IGNORECASE,
)
FASTAPI_ROUTE_RE = re.compile(r"@(?:app|router)\.(get|post|put|patch|delete)\(\s*['\"]([^'\"]+)['\"]")
DB_IMPORT_MAP: Dict[str, str] = {
    "sqlalchemy": "Relational Database",
    "psycopg": "PostgreSQL",
    "psycopg2": "PostgreSQL",
    "pymongo": "MongoDB",
    "redis": "Redis Cache",
    "kafka": "Apache Kafka",
    "boto3": "AWS Cloud Services",
}


def analyze_code_artifact(
    artifact: IngestedArtifact,
    ontology: ArchitectureOntology,
    root_system_id: str,
) -> None:
    """Extract deterministic containers, components, interfaces, and data assets from code."""
    title = artifact.title
    lower_title = title.lower()
    content = artifact.content

    if lower_title.endswith(".py"):
        _analyze_python(title, content, ontology, root_system_id)
    elif lower_title.endswith((".ts", ".tsx", ".js", ".jsx")):
        _analyze_js_ts(title, content, ontology, root_system_id)
    elif lower_title.endswith((".go", ".java")):
        _analyze_compiled_service(title, content, ontology, root_system_id)
    elif lower_title.endswith("dockerfile") or "/dockerfile" in lower_title:
        _analyze_dockerfile(title, content, ontology, root_system_id)
    elif lower_title.endswith("package.json"):
        _analyze_package_json(title, content, ontology, root_system_id)
    elif lower_title.endswith("pyproject.toml"):
        _analyze_pyproject(title, content, ontology, root_system_id)
    elif "docker-compose" in lower_title and lower_title.endswith((".yml", ".yaml")):
        _analyze_docker_compose(title, content, ontology, root_system_id)
    elif lower_title.endswith(".sql"):
        _analyze_sql(title, content, ontology, root_system_id)


HTTP_METHODS = {"get", "post", "put", "patch", "delete", "options", "head"}
PATH_PARAM_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")


def _unparse_expr(node: Optional[ast.AST]) -> str:
    if node is None:
        return "Any"
    if hasattr(ast, "unparse"):
        try:
            return str(ast.unparse(node))
        except Exception:
            return "Any"
    return getattr(node, "id", "Any")


def _extract_router_prefix_and_tags(tree: ast.AST) -> Tuple[str, List[str]]:
    """Detect ``APIRouter(prefix=..., tags=[...])`` declarations in a Python module."""
    prefix = ""
    tags: List[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func_name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
        if func_name != "APIRouter":
            continue
        for kw in node.keywords:
            if kw.arg == "prefix" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                prefix = kw.value.value.rstrip("/")
            elif kw.arg == "tags" and isinstance(kw.value, (ast.List, ast.Tuple)):
                tags = [
                    str(elt.value)
                    for elt in kw.value.elts
                    if isinstance(elt, ast.Constant) and isinstance(elt.value, str)
                ]
    return prefix, tags


def _build_fn_signature(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    prefix = "async def " if isinstance(fn, ast.AsyncFunctionDef) else "def "
    parts: List[str] = []
    for arg in fn.args.args:
        ann = f": {_unparse_expr(arg.annotation)}" if arg.annotation is not None else ""
        parts.append(f"{arg.arg}{ann}")
    ret = f" -> {_unparse_expr(fn.returns)}" if fn.returns is not None else ""
    return f"{prefix}{fn.name}({', '.join(parts)}){ret}"


def _extract_route_decorator(
    dec: ast.AST, router_prefix: str, router_tags: List[str]
) -> Optional[Dict[str, Any]]:
    if not isinstance(dec, ast.Call) or not isinstance(dec.func, ast.Attribute):
        return None
    method = dec.func.attr.lower()
    if method not in HTTP_METHODS:
        return None
    raw_path = ""
    if dec.args and isinstance(dec.args[0], ast.Constant) and isinstance(dec.args[0].value, str):
        raw_path = dec.args[0].value
    full_path = f"{router_prefix}{raw_path}" if raw_path.startswith("/") or not raw_path else raw_path
    full_path = full_path or "/"
    response_model = ""
    status_code = "201" if method == "post" else "200"
    tags = list(router_tags)
    for kw in dec.keywords:
        if kw.arg == "response_model":
            response_model = _unparse_expr(kw.value)
        elif kw.arg == "status_code":
            status_code = _unparse_expr(kw.value)
        elif kw.arg == "tags" and isinstance(kw.value, (ast.List, ast.Tuple)):
            tags = [
                str(elt.value)
                for elt in kw.value.elts
                if isinstance(elt, ast.Constant) and isinstance(elt.value, str)
            ]
    return {
        "method": method.upper(),
        "path": full_path,
        "response_model": response_model,
        "status_code": status_code,
        "tags": tags,
    }


def _extract_endpoint_params(
    fn: ast.FunctionDef | ast.AsyncFunctionDef, route_path: str
) -> List[Dict[str, Any]]:
    path_params = set(PATH_PARAM_RE.findall(route_path))
    num_defaults = len(fn.args.defaults)
    first_default_idx = len(fn.args.args) - num_defaults
    params: List[Dict[str, Any]] = []
    for idx, arg in enumerate(fn.args.args):
        if arg.arg in {"self", "cls", "request", "response"}:
            continue
        ann = _unparse_expr(arg.annotation)
        has_default = idx >= first_default_idx
        default_node = fn.args.defaults[idx - first_default_idx] if has_default else None
        is_depends = isinstance(default_node, ast.Call) and (
            getattr(default_node.func, "id", "") == "Depends"
        )
        if is_depends:
            location = "dependency"
        elif arg.arg in path_params:
            location = "path"
        elif ann[:1].isupper() and ann not in {"Any", "Optional", "List", "Dict", "str", "int", "bool"}:
            location = "body"
        else:
            location = "query"
        params.append(
            {
                "name": arg.arg,
                "type": ann,
                "in": location,
                "required": not has_default,
            }
        )
    return params


def _extract_python_symbols_and_endpoints(
    tree: ast.AST,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Return ``(endpoints, classes, functions)`` extracted from a Python module AST."""
    router_prefix, router_tags = _extract_router_prefix_and_tags(tree)
    endpoints: List[Dict[str, Any]] = []
    classes: List[Dict[str, Any]] = []
    functions: List[Dict[str, Any]] = []

    body = getattr(tree, "body", [])
    for node in body:
        if isinstance(node, ast.ClassDef):
            methods = [
                {
                    "name": item.name,
                    "signature": _build_fn_signature(item),
                    "description": (ast.get_docstring(item) or "").splitlines()[0]
                    if ast.get_docstring(item)
                    else "",
                    "line": item.lineno,
                }
                for item in node.body
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
            ][:20]
            classes.append(
                {
                    "name": node.name,
                    "description": (ast.get_docstring(node) or "").splitlines()[0]
                    if ast.get_docstring(node)
                    else "",
                    "methods": methods,
                    "line": node.lineno,
                }
            )
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            sig = _build_fn_signature(node)
            doc = (ast.get_docstring(node) or "").strip()
            route_meta: Optional[Dict[str, Any]] = None
            for dec in node.decorator_list:
                route_meta = _extract_route_decorator(dec, router_prefix, router_tags)
                if route_meta is not None:
                    break
            if route_meta is not None:
                ret_type = route_meta["response_model"] or _unparse_expr(node.returns)
                endpoints.append(
                    {
                        "method": route_meta["method"],
                        "path": route_meta["path"],
                        "operation_id": node.name,
                        "signature": sig,
                        "description": doc or f"Handles {route_meta['method']} {route_meta['path']}",
                        "parameters": _extract_endpoint_params(node, route_meta["path"]),
                        "response_model": ret_type,
                        "status_code": route_meta["status_code"],
                        "tags": route_meta["tags"],
                        "line": node.lineno,
                    }
                )
            else:
                functions.append(
                    {
                        "name": node.name,
                        "signature": sig,
                        "description": doc.splitlines()[0] if doc else "",
                        "line": node.lineno,
                    }
                )
    return endpoints, classes[:20], functions[:30]


def _analyze_python(title: str, content: str, ontology: ArchitectureOntology, root_system_id: str) -> None:
    comp_id = slugify_id("comp", title.replace("/", "-").replace(".py", ""))
    tree: Optional[ast.AST] = None
    try:
        tree = ast.parse(content)
    except SyntaxError:
        tree = None

    endpoints, classes, functions = (
        _extract_python_symbols_and_endpoints(tree) if tree is not None else ([], [], [])
    )
    mod_doc = (
        (ast.get_docstring(tree) or "").splitlines()[0]
        if isinstance(tree, ast.Module) and ast.get_docstring(tree)
        else ""
    )

    ontology.upsert_entity(
        OntologyEntity(
            id=comp_id,
            name=title,
            kind=OntologyEntityKind.COMPONENT,
            technology="Python",
            description=mod_doc,
            parent_id=root_system_id,
            provenance=[title],
            confidence=0.9,
            attributes={
                "symbols": {"classes": classes, "functions": functions},
                "endpoint_count": len(endpoints),
            },
        )
    )
    ontology.upsert_relation(
        OntologyRelation(
            id=f"rel-{comp_id}-partof-{root_system_id}",
            source_id=comp_id,
            target_id=root_system_id,
            predicate=RelationPredicate.PART_OF,
            provenance=[title],
        )
    )

    if endpoints:
        for ep in endpoints:
            iface_id = slugify_id("iface", f"{ep['method']}-{ep['path']}")
            ontology.upsert_entity(
                OntologyEntity(
                    id=iface_id,
                    name=f"{ep['method']} {ep['path']}",
                    kind=OntologyEntityKind.INTERFACE,
                    technology="HTTP/REST",
                    description=str(ep["description"]),
                    parent_id=comp_id,
                    provenance=[f"{title}:{ep['line']}"],
                    attributes={"openapi_operation": ep},
                )
            )
            ontology.upsert_relation(
                OntologyRelation(
                    id=f"rel-{comp_id}-exposes-{iface_id}",
                    source_id=comp_id,
                    target_id=iface_id,
                    predicate=RelationPredicate.EXPOSES,
                    protocol="HTTPS",
                    provenance=[title],
                )
            )
    else:
        for method, route in FASTAPI_ROUTE_RE.findall(content):
            iface_id = slugify_id("iface", f"{method}-{route}")
            ontology.upsert_entity(
                OntologyEntity(
                    id=iface_id,
                    name=f"{method.upper()} {route}",
                    kind=OntologyEntityKind.INTERFACE,
                    technology="HTTP/REST",
                    parent_id=comp_id,
                    provenance=[title],
                    attributes={
                        "openapi_operation": {
                            "method": method.upper(),
                            "path": route,
                            "operation_id": slugify_id("op", f"{method}-{route}"),
                            "signature": f"{method.upper()} {route}",
                            "description": f"HTTP {method.upper()} endpoint at {route}",
                            "parameters": [],
                            "response_model": "Any",
                            "status_code": "200",
                            "tags": [],
                        }
                    },
                )
            )
            ontology.upsert_relation(
                OntologyRelation(
                    id=f"rel-{comp_id}-exposes-{iface_id}",
                    source_id=comp_id,
                    target_id=iface_id,
                    predicate=RelationPredicate.EXPOSES,
                    protocol="HTTPS",
                    provenance=[title],
                )
            )

    if tree is None:
        return

    imports: List[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append(node.module.split(".")[0])

    for imp in sorted(set(imports)):
        if imp in DB_IMPORT_MAP:
            store_name = DB_IMPORT_MAP[imp]
            store_id = slugify_id("data", store_name)
            ontology.upsert_entity(
                OntologyEntity(
                    id=store_id,
                    name=store_name,
                    kind=OntologyEntityKind.DATA_ASSET,
                    technology=store_name,
                    provenance=[title],
                    tags=["discovered-import"],
                )
            )
            ontology.upsert_relation(
                OntologyRelation(
                    id=f"rel-{comp_id}-uses-{store_id}",
                    source_id=comp_id,
                    target_id=store_id,
                    predicate=RelationPredicate.USES,
                    provenance=[title],
                )
            )


def _analyze_package_json(
    title: str, content: str, ontology: ArchitectureOntology, root_system_id: str
) -> None:
    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        return
    if not isinstance(data, dict):
        return
    pkg_name = str(data.get("name", "Web Frontend"))
    deps = list((data.get("dependencies") or {}).keys())
    tech = "React / TypeScript" if "react" in deps else "Node.js"
    container_id = slugify_id("cont", pkg_name)
    ontology.upsert_entity(
        OntologyEntity(
            id=container_id,
            name=pkg_name,
            kind=OntologyEntityKind.CONTAINER,
            technology=tech,
            parent_id=root_system_id,
            description=str(data.get("description", f"{tech} application container")),
            attributes={"dependencies": deps[:15]},
            provenance=[title],
            confidence=0.95,
        )
    )
    ontology.upsert_relation(
        OntologyRelation(
            id=f"rel-{container_id}-partof-{root_system_id}",
            source_id=container_id,
            target_id=root_system_id,
            predicate=RelationPredicate.PART_OF,
            provenance=[title],
        )
    )


def _analyze_pyproject(title: str, content: str, ontology: ArchitectureOntology, root_system_id: str) -> None:
    match = re.search(r'^\s*name\s*=\s*"([^"]+)"', content, flags=re.MULTILINE)
    pkg_name = match.group(1) if match else "Python Service"
    container_id = slugify_id("cont", pkg_name)
    tech = "FastAPI / Python" if "fastapi" in content.lower() else "Python"
    ontology.upsert_entity(
        OntologyEntity(
            id=container_id,
            name=pkg_name,
            kind=OntologyEntityKind.CONTAINER,
            technology=tech,
            parent_id=root_system_id,
            description=f"{tech} backend service",
            provenance=[title],
            confidence=0.95,
        )
    )
    ontology.upsert_relation(
        OntologyRelation(
            id=f"rel-{container_id}-partof-{root_system_id}",
            source_id=container_id,
            target_id=root_system_id,
            predicate=RelationPredicate.PART_OF,
            provenance=[title],
        )
    )


def _analyze_docker_compose(
    title: str, content: str, ontology: ArchitectureOntology, root_system_id: str
) -> None:
    try:
        parsed = yaml.safe_load(content)
    except yaml.YAMLError:
        return
    if not isinstance(parsed, dict) or not isinstance(parsed.get("services"), dict):
        return
    services = parsed["services"]
    for svc_name, svc_cfg in services.items():
        if not isinstance(svc_cfg, dict):
            continue
        image = str(svc_cfg.get("image", "custom-container"))
        is_db = any(db in image.lower() for db in ("postgres", "mysql", "redis", "mongo", "pgvector"))
        kind = OntologyEntityKind.DATA_ASSET if is_db else OntologyEntityKind.CONTAINER
        svc_id = slugify_id("cont" if not is_db else "data", str(svc_name))
        ontology.upsert_entity(
            OntologyEntity(
                id=svc_id,
                name=str(svc_name),
                kind=kind,
                technology=image,
                parent_id=root_system_id,
                provenance=[title],
                confidence=0.95,
            )
        )
        for dep in svc_cfg.get("depends_on", []) or []:
            dep_name = str(dep)
            dep_id = slugify_id("data" if "postgres" in dep_name or "db" in dep_name else "cont", dep_name)
            ontology.upsert_entity(
                OntologyEntity(
                    id=dep_id,
                    name=dep_name,
                    kind=OntologyEntityKind.DATA_ASSET
                    if "db" in dep_name or "postgres" in dep_name
                    else OntologyEntityKind.CONTAINER,
                    parent_id=root_system_id,
                    provenance=[title],
                )
            )
            ontology.upsert_relation(
                OntologyRelation(
                    id=f"rel-{svc_id}-depends-{dep_id}",
                    source_id=svc_id,
                    target_id=dep_id,
                    predicate=RelationPredicate.DEPENDS_ON,
                    provenance=[title],
                )
            )


def _analyze_sql(title: str, content: str, ontology: ArchitectureOntology, root_system_id: str) -> None:
    for table_name in SQL_TABLE_RE.findall(content):
        table_id = slugify_id("data", table_name)
        ontology.upsert_entity(
            OntologyEntity(
                id=table_id,
                name=table_name,
                kind=OntologyEntityKind.DATA_ASSET,
                technology="SQL Table",
                parent_id=root_system_id,
                provenance=[title],
                tags=["schema", "table"],
                confidence=0.95,
            )
        )
        ontology.upsert_term(
            BusinessTerm(
                id=slugify_id("term", table_name),
                term=table_name.replace("_", " ").title(),
                definition=f"Data entity backed by SQL table `{table_name}` discovered in {title}.",
                linked_entity_ids=[table_id],
                source=title,
            )
        )


def _analyze_js_ts(title: str, content: str, ontology: ArchitectureOntology, root_system_id: str) -> None:
    tech = "TypeScript / React" if title.lower().endswith(".tsx") else "TypeScript / JavaScript"
    comp_id = slugify_id("comp", title.replace("/", "-").rsplit(".", 1)[0])
    ontology.upsert_entity(
        OntologyEntity(
            id=comp_id,
            name=title,
            kind=OntologyEntityKind.COMPONENT,
            technology=tech,
            parent_id=root_system_id,
            provenance=[title],
            confidence=0.88,
        )
    )
    ontology.upsert_relation(
        OntologyRelation(
            id=f"rel-{comp_id}-partof-{root_system_id}",
            source_id=comp_id,
            target_id=root_system_id,
            predicate=RelationPredicate.PART_OF,
            provenance=[title],
        )
    )
    for match in re.findall(r"""fetch\(\s*[`'"]([^`'"]+)[`'"]""", content):
        if match.startswith(("/", "http")):
            iface_id = slugify_id("iface", match[:48])
            ontology.upsert_entity(
                OntologyEntity(
                    id=iface_id,
                    name=f"HTTP {match[:48]}",
                    kind=OntologyEntityKind.INTERFACE,
                    technology="HTTP/REST",
                    parent_id=comp_id,
                    provenance=[title],
                )
            )
            ontology.upsert_relation(
                OntologyRelation(
                    id=f"rel-{comp_id}-uses-{iface_id}",
                    source_id=comp_id,
                    target_id=iface_id,
                    predicate=RelationPredicate.USES,
                    protocol="HTTPS",
                    provenance=[title],
                )
            )


def _analyze_compiled_service(
    title: str, content: str, ontology: ArchitectureOntology, root_system_id: str
) -> None:
    tech = "Go" if title.lower().endswith(".go") else "Java"
    comp_id = slugify_id("comp", title.replace("/", "-").rsplit(".", 1)[0])
    ontology.upsert_entity(
        OntologyEntity(
            id=comp_id,
            name=title,
            kind=OntologyEntityKind.COMPONENT,
            technology=tech,
            parent_id=root_system_id,
            provenance=[title],
            confidence=0.88,
        )
    )
    ontology.upsert_relation(
        OntologyRelation(
            id=f"rel-{comp_id}-partof-{root_system_id}",
            source_id=comp_id,
            target_id=root_system_id,
            predicate=RelationPredicate.PART_OF,
            provenance=[title],
        )
    )


def _analyze_dockerfile(
    title: str, content: str, ontology: ArchitectureOntology, root_system_id: str
) -> None:
    images = re.findall(r"^\s*FROM\s+([^\s]+)", content, flags=re.IGNORECASE | re.MULTILINE)
    base_img = images[-1] if images else "Docker Container"
    cont_id = slugify_id("cont", title.replace("/", "-"))
    ontology.upsert_entity(
        OntologyEntity(
            id=cont_id,
            name=title,
            kind=OntologyEntityKind.CONTAINER,
            technology=f"Docker ({base_img})",
            parent_id=root_system_id,
            description=f"Containerized runtime built from `{base_img}`.",
            provenance=[title],
            confidence=0.92,
        )
    )
    ontology.upsert_relation(
        OntologyRelation(
            id=f"rel-{cont_id}-partof-{root_system_id}",
            source_id=cont_id,
            target_id=root_system_id,
            predicate=RelationPredicate.PART_OF,
            provenance=[title],
        )
    )
