"""Unified JSON/YAML serialization and JSON Schema validation helpers."""

from __future__ import annotations

import json
from typing import Any, Dict, List

import jsonschema
import yaml


def dumps_data(data: Any, fmt: str = "json") -> str:
    """Serialize Python data structures into canonical JSON or YAML."""
    normalized = fmt.strip().lower()
    if normalized == "json":
        return json.dumps(data, indent=2, sort_keys=False, ensure_ascii=False)
    if normalized in {"yaml", "yml"}:
        return str(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))
    raise ValueError(f"Unsupported serialization format: {fmt!r}")


def loads_data(raw: str, fmt: str = "json") -> Any:
    """Safely deserialize JSON or YAML strings."""
    normalized = fmt.strip().lower()
    if normalized == "json":
        return json.loads(raw)
    if normalized in {"yaml", "yml"}:
        return yaml.safe_load(raw)
    raise ValueError(f"Unsupported serialization format: {fmt!r}")


def validate_json_schema(instance: Any, schema: Dict[str, Any]) -> List[str]:
    """Validate an object against a JSON Schema and return human-readable error strings."""
    validator = jsonschema.Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(instance), key=lambda err: list(err.path))
    messages: List[str] = []
    for err in errors:
        path = ".".join(str(part) for part in err.path) or "$"
        messages.append(f"{path}: {err.message}")
    return messages
