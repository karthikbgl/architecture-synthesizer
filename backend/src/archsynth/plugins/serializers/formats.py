"""JSON and YAML serializer plugins backed by shared DRY serialization utilities."""

from __future__ import annotations

from typing import Any, Dict

from archsynth.plugins.base import SerializerPlugin
from archsynth.utils.serialization import dumps_data


class JsonSerializerPlugin(SerializerPlugin):
    """Serializes architecture specifications as canonical JSON."""

    name = "json"
    display_name = "JSON"
    description = "Canonical indented JSON serialization."
    media_type = "application/json"
    file_extension = ".json"

    def serialize(self, payload: Dict[str, Any]) -> str:
        return dumps_data(payload, fmt="json")


class YamlSerializerPlugin(SerializerPlugin):
    """Serializes architecture specifications as clean YAML."""

    name = "yaml"
    display_name = "YAML"
    description = "Clean, human-readable YAML serialization."
    media_type = "application/yaml"
    file_extension = ".yaml"

    def serialize(self, payload: Dict[str, Any]) -> str:
        return dumps_data(payload, fmt="yaml")


class MarkdownSerializerPlugin(SerializerPlugin):
    """Serializes architecture specifications as structured GitHub-flavored Markdown."""

    name = "markdown"
    display_name = "Markdown"
    description = "Structured, human-readable Markdown specification (.md)."
    media_type = "text/markdown"
    file_extension = ".md"

    def serialize(self, payload: Dict[str, Any]) -> str:
        return dumps_data(payload, fmt="markdown")
