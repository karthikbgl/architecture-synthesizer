"""C4 Model architecture output formatter plugin with JSON Schema validation."""

from __future__ import annotations

from typing import Any, Dict, List

from archsynth.domain.ontology import ArchitectureOntology, OntologyEntityKind
from archsynth.plugins.base import OutputFormatterPlugin
from archsynth.utils.serialization import validate_json_schema

C4_OUTPUT_SCHEMA: Dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["standard", "version", "project", "elements", "relationships", "views"],
    "properties": {
        "standard": {"const": "C4"},
        "version": {"type": "string"},
        "project": {"type": "object", "required": ["id", "name"]},
        "elements": {
            "type": "object",
            "required": ["people", "softwareSystems", "containers", "components"],
        },
        "relationships": {"type": "array"},
        "views": {"type": "object", "required": ["systemContext", "container", "component"]},
    },
}


class C4OutputPlugin(OutputFormatterPlugin):
    """Projects canonical ArchitectureOntology into structured C4 Model representation."""

    name = "c4"
    display_name = "C4 Model"
    description = "Generates C4 Model Context, Container, and Component elements and relationships."

    def render(self, ontology: ArchitectureOntology) -> Dict[str, Any]:
        people: List[Dict[str, Any]] = []
        systems: List[Dict[str, Any]] = []
        containers: List[Dict[str, Any]] = []
        components: List[Dict[str, Any]] = []

        for entity in ontology.entities:
            item = {
                "id": entity.id,
                "name": entity.name,
                "description": entity.description,
                "technology": entity.technology or "Unspecified",
                "tags": entity.tags,
                "certified": entity.certified,
                "provenance": entity.provenance,
            }
            if entity.kind == OntologyEntityKind.ACTOR:
                people.append(item)
            elif entity.kind == OntologyEntityKind.SYSTEM:
                systems.append(item)
            elif entity.kind in {
                OntologyEntityKind.CONTAINER,
                OntologyEntityKind.DATA_ASSET,
                OntologyEntityKind.INTERFACE,
            }:
                item["systemId"] = entity.parent_id
                containers.append(item)
            else:
                item["parentId"] = entity.parent_id
                components.append(item)

        relationships = [
            {
                "id": rel.id,
                "sourceId": rel.source_id,
                "destinationId": rel.target_id,
                "description": rel.description or rel.predicate.value.replace("_", " "),
                "technology": rel.protocol or "HTTPS",
                "predicate": rel.predicate.value,
            }
            for rel in ontology.relations
        ]

        return {
            "standard": "C4",
            "version": "1.0",
            "project": {
                "id": ontology.project_id,
                "name": ontology.project_name,
                "ontologyEngine": ontology.engine,
                "ontologyVersion": ontology.version,
            },
            "elements": {
                "people": people,
                "softwareSystems": systems,
                "containers": containers,
                "components": components,
            },
            "relationships": relationships,
            "views": {
                "systemContext": [s["id"] for s in systems] + [p["id"] for p in people],
                "container": [c["id"] for c in containers],
                "component": [c["id"] for c in components],
            },
            "readProfile": ontology.metadata.get("read_profile", {}),
            "sourcesProcessed": {
                "codeFilesRead": ontology.metadata.get("code_files_read", []),
                "documentationProcessed": ontology.metadata.get("docs_processed", []),
                "diagramsProcessed": ontology.metadata.get("diagrams_processed", []),
                "conversationsProcessed": ontology.metadata.get("conversations_processed", []),
                "artifacts": ontology.metadata.get("processed_artifacts", []),
            },
        }

    def validate_output(self, payload: Dict[str, Any]) -> List[str]:
        return validate_json_schema(payload, C4_OUTPUT_SCHEMA)
