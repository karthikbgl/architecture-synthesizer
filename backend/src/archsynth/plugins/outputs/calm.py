"""FINOS CALM (Common Architecture Language Model) output formatter with JSON Schema validation."""

from __future__ import annotations

from typing import Any, Dict, List

from archsynth.domain.ontology import ArchitectureOntology, OntologyEntityKind
from archsynth.plugins.base import OutputFormatterPlugin
from archsynth.utils.serialization import validate_json_schema

CALM_SCHEMA_URL = "https://calm.finos.org/release/1.0/meta/calm.json"

CALM_VALIDATION_SCHEMA: Dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["$schema", "unique-id", "name", "nodes", "relationships"],
    "properties": {
        "$schema": {"type": "string"},
        "unique-id": {"type": "string", "minLength": 1},
        "name": {"type": "string", "minLength": 1},
        "description": {"type": "string"},
        "nodes": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["unique-id", "node-type", "name", "description"],
                "properties": {
                    "unique-id": {"type": "string", "minLength": 1},
                    "node-type": {
                        "type": "string",
                        "enum": [
                            "actor",
                            "system",
                            "service",
                            "database",
                            "webclient",
                            "network",
                            "ecosystem",
                            "queue",
                        ],
                    },
                    "name": {"type": "string"},
                    "description": {"type": "string"},
                    "interfaces": {"type": "array"},
                },
            },
        },
        "relationships": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["unique-id", "description", "relationship-type"],
            },
        },
        "controls": {"type": "object"},
        "metadata": {"type": "array"},
    },
}


def _map_calm_node_type(kind: OntologyEntityKind, technology: str) -> str:
    lower_tech = technology.lower()
    if kind == OntologyEntityKind.ACTOR:
        return "actor"
    if kind == OntologyEntityKind.SYSTEM:
        return "system"
    if kind == OntologyEntityKind.DATA_ASSET:
        if any(q in lower_tech for q in ("kafka", "queue", "rabbit", "sqs")):
            return "queue"
        return "database"
    if kind == OntologyEntityKind.CONTAINER and any(
        ui in lower_tech for ui in ("react", "vue", "angular", "web", "browser")
    ):
        return "webclient"
    return "service"


class CalmOutputPlugin(OutputFormatterPlugin):
    """Generates FINOS CALM 1.0 compliant architecture specifications."""

    name = "calm"
    display_name = "FINOS CALM"
    description = (
        "Generates FINOS Common Architecture Language Model (CALM) nodes, interfaces, "
        "relationships, and controls."
    )

    def render(self, ontology: ArchitectureOntology) -> Dict[str, Any]:
        nodes: List[Dict[str, Any]] = []
        controls: Dict[str, Any] = {}
        interfaces_by_parent: Dict[str, List[Dict[str, Any]]] = {}

        for entity in ontology.entities:
            if entity.kind == OntologyEntityKind.INTERFACE:
                interfaces_by_parent.setdefault(entity.parent_id or "", []).append(
                    {
                        "unique-id": entity.id,
                        "protocol": entity.technology or "HTTPS",
                        "host": entity.name,
                    }
                )
            elif entity.kind == OntologyEntityKind.CONTROL:
                controls[entity.id] = {
                    "description": entity.description or entity.name,
                    "requirements": [
                        {
                            "control-requirement-url": f"urn:archsynth:control:{entity.id}",
                            "control-config-url": f"urn:archsynth:config:{entity.id}",
                        }
                    ],
                }

        node_ids = set()
        for entity in ontology.entities:
            if entity.kind in {OntologyEntityKind.CONTROL, OntologyEntityKind.INTERFACE}:
                continue
            node_ids.add(entity.id)
            node: Dict[str, Any] = {
                "unique-id": entity.id,
                "node-type": _map_calm_node_type(entity.kind, entity.technology),
                "name": entity.name,
                "description": entity.description or entity.name,
            }
            if entity.id in interfaces_by_parent:
                node["interfaces"] = interfaces_by_parent[entity.id]
            nodes.append(node)

        relationships: List[Dict[str, Any]] = []
        for rel in ontology.relations:
            if rel.source_id not in node_ids or rel.target_id not in node_ids:
                continue
            relationships.append(
                {
                    "unique-id": rel.id,
                    "description": rel.description
                    or f"{rel.source_id} {rel.predicate.value} {rel.target_id}",
                    "protocol": rel.protocol or "HTTPS",
                    "relationship-type": {
                        "connects": {
                            "source": {"node": rel.source_id},
                            "destination": {"node": rel.target_id},
                        }
                    },
                }
            )

        return {
            "$schema": CALM_SCHEMA_URL,
            "unique-id": f"arch-{ontology.project_id}",
            "name": ontology.project_name,
            "description": ontology.description or f"CALM architecture for {ontology.project_name}",
            "nodes": nodes,
            "relationships": relationships,
            "controls": controls,
            "metadata": [
                {
                    "ontologyEngine": ontology.engine,
                    "ontologyVersion": ontology.version,
                    "businessTerms": [t.model_dump() for t in ontology.business_terms],
                    "readProfile": ontology.metadata.get("read_profile", {}),
                    "sourcesProcessed": {
                        "codeFilesRead": ontology.metadata.get("code_files_read", []),
                        "documentationProcessed": ontology.metadata.get("docs_processed", []),
                        "diagramsProcessed": ontology.metadata.get("diagrams_processed", []),
                        "conversationsProcessed": ontology.metadata.get("conversations_processed", []),
                        "artifacts": ontology.metadata.get("processed_artifacts", []),
                    },
                    "entityProvenance": {e.id: e.provenance for e in ontology.entities if e.provenance},
                }
            ],
        }

    def validate_output(self, payload: Dict[str, Any]) -> List[str]:
        return validate_json_schema(payload, CALM_VALIDATION_SCHEMA)
