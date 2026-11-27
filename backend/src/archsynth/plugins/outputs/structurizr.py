"""Structurizr Workspace output formatter plugin with JSON Schema validation."""

from __future__ import annotations

from typing import Any, Dict, List

from archsynth.domain.ontology import ArchitectureOntology, OntologyEntityKind
from archsynth.plugins.base import OutputFormatterPlugin
from archsynth.utils.serialization import validate_json_schema

STRUCTURIZR_SCHEMA: Dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["name", "description", "model", "views"],
    "properties": {
        "name": {"type": "string", "minLength": 1},
        "description": {"type": "string"},
        "model": {
            "type": "object",
            "required": ["people", "softwareSystems"],
        },
        "views": {
            "type": "object",
            "required": ["systemContextViews", "containerViews", "styles"],
        },
    },
}


class StructurizrOutputPlugin(OutputFormatterPlugin):
    """Renders Structurizr Workspace JSON/YAML compatible with Structurizr Lite & CLI."""

    name = "structurizr"
    display_name = "Structurizr Workspace"
    description = "Generates Structurizr Workspace model, relationships, views, and styles."

    def render(self, ontology: ArchitectureOntology) -> Dict[str, Any]:
        rel_by_source: Dict[str, List[Dict[str, Any]]] = {}
        for rel in ontology.relations:
            rel_by_source.setdefault(rel.source_id, []).append(
                {
                    "id": rel.id,
                    "sourceId": rel.source_id,
                    "destinationId": rel.target_id,
                    "description": rel.description or rel.predicate.value,
                    "technology": rel.protocol or "HTTPS",
                }
            )

        people: List[Dict[str, Any]] = []
        containers_by_parent: Dict[str, List[Dict[str, Any]]] = {}
        components_by_parent: Dict[str, List[Dict[str, Any]]] = {}
        systems: List[Dict[str, Any]] = []

        for entity in ontology.entities:
            if entity.kind == OntologyEntityKind.COMPONENT:
                components_by_parent.setdefault(entity.parent_id or "", []).append(
                    {
                        "id": entity.id,
                        "name": entity.name,
                        "description": entity.description,
                        "technology": entity.technology or "Component",
                        "tags": ",".join(["Element", "Component", *entity.tags]),
                        "relationships": rel_by_source.get(entity.id, []),
                    }
                )

        for entity in ontology.entities:
            if entity.kind in {
                OntologyEntityKind.CONTAINER,
                OntologyEntityKind.DATA_ASSET,
                OntologyEntityKind.INTERFACE,
            }:
                containers_by_parent.setdefault(entity.parent_id or "", []).append(
                    {
                        "id": entity.id,
                        "name": entity.name,
                        "description": entity.description,
                        "technology": entity.technology or entity.kind.value,
                        "tags": ",".join(["Element", "Container", *entity.tags]),
                        "components": components_by_parent.get(entity.id, []),
                        "relationships": rel_by_source.get(entity.id, []),
                    }
                )

        for entity in ontology.entities:
            if entity.kind == OntologyEntityKind.ACTOR:
                people.append(
                    {
                        "id": entity.id,
                        "name": entity.name,
                        "description": entity.description,
                        "tags": ",".join(["Element", "Person", *entity.tags]),
                        "relationships": rel_by_source.get(entity.id, []),
                    }
                )
            elif entity.kind == OntologyEntityKind.SYSTEM:
                systems.append(
                    {
                        "id": entity.id,
                        "name": entity.name,
                        "description": entity.description,
                        "tags": ",".join(["Element", "Software System", *entity.tags]),
                        "containers": containers_by_parent.get(entity.id, []),
                        "relationships": rel_by_source.get(entity.id, []),
                    }
                )

        primary_sys_id = systems[0]["id"] if systems else ontology.project_id
        return {
            "name": ontology.project_name,
            "description": ontology.description or f"Structurizr workspace for {ontology.project_name}",
            "properties": {
                "archsynth.ontology.engine": ontology.engine,
                "archsynth.ontology.version": str(ontology.version),
                "archsynth.sources.code_files_read": ", ".join(ontology.metadata.get("code_files_read", [])),
                "archsynth.sources.docs_processed": ", ".join(ontology.metadata.get("docs_processed", [])),
                "archsynth.sources.diagrams_processed": ", ".join(
                    ontology.metadata.get("diagrams_processed", [])
                ),
            },
            "readProfile": ontology.metadata.get("read_profile", {}),
            "sourcesProcessed": {
                "codeFilesRead": ontology.metadata.get("code_files_read", []),
                "documentationProcessed": ontology.metadata.get("docs_processed", []),
                "diagramsProcessed": ontology.metadata.get("diagrams_processed", []),
                "conversationsProcessed": ontology.metadata.get("conversations_processed", []),
                "artifacts": ontology.metadata.get("processed_artifacts", []),
            },
            "model": {
                "people": people,
                "softwareSystems": systems,
            },
            "views": {
                "systemContextViews": [
                    {
                        "key": "SystemContext",
                        "softwareSystemId": primary_sys_id,
                        "description": f"System Context view for {ontology.project_name}",
                    }
                ],
                "containerViews": [
                    {
                        "key": "Containers",
                        "softwareSystemId": primary_sys_id,
                        "description": f"Container view for {ontology.project_name}",
                    }
                ],
                "styles": {
                    "elements": [
                        {"tag": "Person", "shape": "Person", "background": "#08427b", "color": "#ffffff"},
                        {"tag": "Software System", "background": "#1168bd", "color": "#ffffff"},
                        {"tag": "Container", "background": "#438dd5", "color": "#ffffff"},
                    ]
                },
            },
        }

    def validate_output(self, payload: Dict[str, Any]) -> List[str]:
        return validate_json_schema(payload, STRUCTURIZR_SCHEMA)
