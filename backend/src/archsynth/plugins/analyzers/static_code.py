"""Deterministic static code, manifest, SQL schema, and IaC architecture extractor."""

from __future__ import annotations

import ast
import json
import re
from typing import Dict, List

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


def _analyze_python(title: str, content: str, ontology: ArchitectureOntology, root_system_id: str) -> None:
    comp_id = slugify_id("comp", title.replace("/", "-").replace(".py", ""))
    ontology.upsert_entity(
        OntologyEntity(
            id=comp_id,
            name=title,
            kind=OntologyEntityKind.COMPONENT,
            technology="Python",
            parent_id=root_system_id,
            provenance=[title],
            confidence=0.9,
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

    # Extract HTTP routes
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

    # Parse AST safely to detect external datastore/service dependencies
    try:
        tree = ast.parse(content)
    except SyntaxError:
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
