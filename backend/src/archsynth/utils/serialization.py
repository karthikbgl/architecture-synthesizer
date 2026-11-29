"""Unified JSON/YAML/Markdown serialization and JSON Schema validation helpers."""

from __future__ import annotations

import json
from typing import Any, Dict, List

import jsonschema
import yaml


def _render_markdown_value(value: Any, depth: int = 2) -> List[str]:
    """Recursively render a dict/list architecture payload as clean GitHub-flavored Markdown."""
    lines: List[str] = []
    if isinstance(value, dict):
        for key, val in value.items():
            title = str(key).replace("_", " ").replace("-", " ").strip().title()
            if isinstance(val, (dict, list)):
                if not val:
                    continue
                heading = "#" * min(depth, 6)
                lines.append(f"{heading} {title}")
                lines.append("")
                lines.extend(_render_markdown_value(val, depth + 1))
                lines.append("")
            else:
                lines.append(f"- **{title}**: {val}")
    elif isinstance(value, list):
        if value and all(isinstance(item, dict) for item in value):
            table_cols = ("name", "id", "node-type", "kind", "type", "technology", "description")
            sample_keys = [k for k in table_cols if any(k in item for item in value)]
            if sample_keys:
                col_labels = [k.replace("-", " ").replace("_", " ").title() for k in sample_keys]
                header = "| " + " | ".join(col_labels) + " |"
                sep = "| " + " | ".join("---" for _ in sample_keys) + " |"
                lines.extend([header, sep])
                for item in value:
                    cells = [
                        str(item.get(k, "")).replace("\n", " ").replace("|", "\\|")[:120] for k in sample_keys
                    ]
                    lines.append("| " + " | ".join(cells) + " |")
            else:
                for item in value:
                    pairs = [f"**{k}**: {v}" for k, v in item.items() if not isinstance(v, (dict, list))]
                    summary = ", ".join(pairs)
                    lines.append(f"- {summary or json.dumps(item, ensure_ascii=False)}")
        else:
            for item in value:
                lines.append(f"- {item}")
    else:
        lines.append(str(value))
    return lines


def dumps_data(data: Any, fmt: str = "json") -> str:
    """Serialize Python data structures into canonical JSON, YAML, or Markdown."""
    normalized = fmt.strip().lower()
    if normalized == "json":
        return json.dumps(data, indent=2, sort_keys=False, ensure_ascii=False)
    if normalized in {"yaml", "yml"}:
        return str(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))
    if normalized in {"markdown", "md"}:
        title = "Architecture Specification"
        if isinstance(data, dict):
            title = str(data.get("name") or data.get("title") or data.get("system") or title)
        body = _render_markdown_value(data, depth=2)
        return "\n".join([f"# {title}", "", *body]).strip() + "\n"
    raise ValueError(f"Unsupported serialization format: {fmt!r}")


def loads_data(raw: str, fmt: str = "json") -> Any:
    """Safely deserialize JSON, YAML, or Markdown strings."""
    normalized = fmt.strip().lower()
    if normalized == "json":
        return json.loads(raw)
    if normalized in {"yaml", "yml"}:
        return yaml.safe_load(raw)
    if normalized in {"markdown", "md"}:
        if not raw.strip():
            raise ValueError("Markdown specification cannot be empty.")
        return {"format": "markdown", "content": raw}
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
