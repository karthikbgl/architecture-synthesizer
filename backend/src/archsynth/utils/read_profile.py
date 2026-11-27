"""Utilities for tracking how information was read and recommending architecture outputs."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

from archsynth.domain.models import IngestedArtifact

CANONICAL_READ_CHANNELS: Tuple[str, ...] = ("code", "document", "diagram", "conversation")

CHANNEL_RECOMMENDATIONS: Dict[str, Tuple[str, str]] = {
    "code": (
        "c4",
        "Information was primarily read from source code; C4 Model best represents discovered "
        "containers, components, interfaces, and datastores.",
    ),
    "diagram": (
        "structurizr",
        "Information was primarily read from architecture diagrams; Structurizr best preserves "
        "visual views and element hierarchies.",
    ),
    "document": (
        "calm",
        "Information was primarily read from documentation/wikis; FINOS CALM 1.0 + visual "
        "architecture diagrams and blueprint best capture documented modules, controls, and flows.",
    ),
    "conversation": (
        "calm",
        "Information was primarily read from conversational studio transcripts; FINOS CALM 1.0 "
        "best formalizes requirements, nodes, relationships, and controls.",
    ),
    "hybrid": (
        "calm",
        "Information was read across multiple channels (code, docs, diagrams, or chat); "
        "FINOS CALM 1.0 unifies nodes, interfaces, controls, and multi-source provenance.",
    ),
    "none": (
        "calm",
        "No source artifacts have been read yet; defaulting to FINOS CALM 1.0.",
    ),
}


def normalize_read_channel(artifact_type: str) -> str:
    """Normalize an artifact_type into one of the four canonical read channels."""
    lowered = artifact_type.strip().lower()
    if lowered in {"code", "schema"}:
        return "code"
    if lowered in {"document", "wiki"}:
        return "document"
    if lowered == "diagram":
        return "diagram"
    if lowered == "conversation":
        return "conversation"
    return "document"


PLUGIN_READ_METHODS: Dict[str, str] = {
    "github": "github_rest_api",
    "gitlab": "gitlab_rest_api",
    "local_folder": "local_filesystem",
    "confluence": "confluence_rest_api",
    "conversational": "conversational_transcript",
}


def infer_read_method(artifact: IngestedArtifact) -> str:
    """Return the specific mechanism used to read an artifact."""
    explicit = artifact.metadata.get("read_method")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()

    plugin = artifact.plugin_name.lower()
    if plugin in PLUGIN_READ_METHODS:
        return PLUGIN_READ_METHODS[plugin]

    title = artifact.title.lower()
    if plugin == "diagram":
        return _infer_diagram_method(title, artifact.metadata)
    if plugin == "document":
        if title.endswith(".docx"):
            return "docx_parser"
        return "markdown_parser" if title.endswith(".md") else "inline_document"
    return f"{plugin}_reader"


def _infer_diagram_method(title: str, metadata: Dict[str, Any]) -> str:
    if title.endswith(".svg"):
        return "svg_xml_parser"
    if title.endswith((".mmd", ".mermaid", ".puml")):
        return "diagram_dsl_parser"
    if metadata.get("image_base64"):
        return "image_vision_input"
    return "diagram_parser"


def build_read_profile(
    artifacts: Sequence[IngestedArtifact],
    selected_channels: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """Summarize how information was read and recommend the best-fit architecture output."""
    buckets: Dict[str, Dict[str, Any]] = {
        ch: {"count": 0, "char_count": 0, "methods": set(), "plugins": set(), "titles": []}
        for ch in CANONICAL_READ_CHANNELS
    }
    for art in artifacts:
        ch = normalize_read_channel(str(art.metadata.get("read_channel") or art.artifact_type))
        method = infer_read_method(art)
        bucket = buckets[ch]
        bucket["count"] += 1
        bucket["char_count"] += len(art.content)
        bucket["methods"].add(method)
        bucket["plugins"].add(art.plugin_name)
        bucket["titles"].append(art.title)

    total = len(artifacts)
    active = [(ch, b["count"]) for ch, b in buckets.items() if b["count"] > 0]
    if total == 0:
        dominant = "none"
    elif len(active) == 1:
        dominant = active[0][0]
    else:
        top_ch, top_count = max(active, key=lambda item: item[1])
        dominant = top_ch if (top_count / total) >= 0.75 else "hybrid"

    rec_target, rec_reason = CHANNEL_RECOMMENDATIONS[dominant]
    serialized_channels: Dict[str, Any] = {
        ch: {
            "count": b["count"],
            "char_count": b["char_count"],
            "methods": sorted(b["methods"]),
            "plugins": sorted(b["plugins"]),
            "titles": b["titles"][:25],
        }
        for ch, b in buckets.items()
    }
    normalized_selected: List[str] = (
        [normalize_read_channel(c) for c in selected_channels]
        if selected_channels
        else list(CANONICAL_READ_CHANNELS)
    )
    return {
        "total_artifacts": total,
        "dominant_channel": dominant,
        "selected_channels": sorted(set(normalized_selected)),
        "recommended_output_target": rec_target,
        "recommendation_reason": rec_reason,
        "channels": serialized_channels,
    }
