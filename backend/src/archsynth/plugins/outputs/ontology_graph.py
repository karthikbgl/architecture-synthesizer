"""Semantic Architecture Ontology JSON-LD / Knowledge Graph output plugin."""

from __future__ import annotations

from typing import Any, Dict, List

from archsynth.domain.ontology import ArchitectureOntology
from archsynth.plugins.base import OutputFormatterPlugin
from archsynth.utils.artifacts import generate_architecture_blueprint, generate_mermaid_diagram
from archsynth.utils.serialization import validate_json_schema

ONTOLOGY_GRAPH_SCHEMA: Dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["@context", "@type", "projectId", "engine", "entities", "relations", "businessTerms"],
    "properties": {
        "@context": {"type": "object"},
        "@type": {"const": "ArchitectureOntology"},
        "projectId": {"type": "string"},
        "engine": {"type": "string"},
        "entities": {"type": "array"},
        "relations": {"type": "array"},
        "businessTerms": {"type": "array"},
    },
}


class OntologyGraphOutputPlugin(OutputFormatterPlugin):
    """Exports the semantic architecture ontology as a JSON-LD compatible knowledge graph."""

    name = "ontology_graph"
    display_name = "Ontology Knowledge Graph (JSON-LD)"
    description = "Exports semantic entities, triples, provenance, and certified business terms in JSON-LD."

    def render(self, ontology: ArchitectureOntology) -> Dict[str, Any]:
        return {
            "@context": {
                "@vocab": "https://archsynth.io/ontology/v1#",
                "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
                "prov": "http://www.w3.org/ns/prov#",
            },
            "@type": "ArchitectureOntology",
            "projectId": ontology.project_id,
            "projectName": ontology.project_name,
            "version": ontology.version,
            "engine": ontology.engine,
            "entities": [e.model_dump() for e in ontology.entities],
            "relations": [r.model_dump() for r in ontology.relations],
            "businessTerms": [t.model_dump() for t in ontology.business_terms],
            "architectureDiagramMermaid": generate_mermaid_diagram(ontology),
            "architectureBlueprint": generate_architecture_blueprint(ontology),
            "readProfile": ontology.metadata.get("read_profile", {}),
        }

    def validate_output(self, payload: Dict[str, Any]) -> List[str]:
        return validate_json_schema(payload, ONTOLOGY_GRAPH_SCHEMA)
