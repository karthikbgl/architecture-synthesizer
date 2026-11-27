"""Architecture diagram connector supporting SVG XML, PNG/JPG/WebP vision, and Mermaid/PlantUML."""

from __future__ import annotations

import base64
import mimetypes
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from defusedxml import ElementTree as SafeElementTree
from pydantic import BaseModel, Field

from archsynth.domain.models import IngestedArtifact
from archsynth.plugins.base import SourcePlugin
from archsynth.utils.files import ensure_safe_path, read_limited_bytes, validate_extension

ALLOWED_DIAGRAM_EXTENSIONS = (".svg", ".png", ".jpg", ".jpeg", ".webp", ".mmd", ".puml")
TEXT_DIAGRAM_EXTS = {".mmd", ".puml"}


class DiagramSourceConfig(BaseModel):
    """Configuration for ingesting architecture diagram images or text DSLs."""

    file_path: Optional[str] = Field(
        default=None, description="Path to SVG/PNG/JPG/WebP/Mermaid/PlantUML file"
    )
    inline_diagram: Optional[str] = Field(default=None, description="Inline Mermaid/PlantUML/SVG text")
    title: str = Field(default="Architecture Diagram", description="Diagram title")
    caption: str = Field(default="", description="Optional architect caption describing diagram elements")
    max_bytes: int = Field(default=5 * 1024 * 1024, ge=1024, le=20 * 1024 * 1024)


class DiagramSourcePlugin(SourcePlugin):
    """Extracts text labels from SVG/Mermaid/PlantUML and prepares binary images for multimodal LLMs."""

    name = "diagram"
    display_name = "Architecture Diagram"
    description = "Ingests SVG, PNG/JPG/WebP diagrams (with multimodal vision bridge), and Mermaid/PlantUML."
    config_model = DiagramSourceConfig

    def ingest(
        self,
        source_id: str,
        config: Dict[str, Any],
        context: Optional[Dict[str, Any]] = None,
    ) -> List[IngestedArtifact]:
        parsed = DiagramSourceConfig.model_validate(config)
        if parsed.inline_diagram:
            extracted = (
                self._extract_svg_labels(parsed.inline_diagram)
                if "<svg" in parsed.inline_diagram.lower()
                else parsed.inline_diagram
            )
            content = f"{parsed.caption}\n{extracted}".strip()
            return [
                IngestedArtifact(
                    source_id=source_id,
                    plugin_name=self.name,
                    artifact_type="diagram",
                    title=parsed.title,
                    content=content,
                    location="inline://diagram",
                )
            ]
        if not parsed.file_path:
            return []

        allowed_roots: List[Path] = (context or {}).get("allowed_local_roots", [Path(".").resolve()])
        safe_path = ensure_safe_path(parsed.file_path, allowed_roots)
        ext = validate_extension(safe_path.name, ALLOWED_DIAGRAM_EXTENSIONS)
        raw_bytes = read_limited_bytes(safe_path, parsed.max_bytes)

        if ext == ".svg":
            svg_text = raw_bytes.decode("utf-8", errors="ignore")
            labels = self._extract_svg_labels(svg_text)
            return [
                IngestedArtifact(
                    source_id=source_id,
                    plugin_name=self.name,
                    artifact_type="diagram",
                    title=parsed.title or safe_path.name,
                    content=f"{parsed.caption}\n{labels}".strip(),
                    location=str(safe_path),
                    mime_type="image/svg+xml",
                    metadata={"format": "svg"},
                )
            ]

        if ext in TEXT_DIAGRAM_EXTS:
            dsl = raw_bytes.decode("utf-8", errors="ignore")
            return [
                IngestedArtifact(
                    source_id=source_id,
                    plugin_name=self.name,
                    artifact_type="diagram",
                    title=parsed.title or safe_path.name,
                    content=f"{parsed.caption}\n{dsl}".strip(),
                    location=str(safe_path),
                    mime_type="text/plain",
                    metadata={"format": ext.lstrip(".")},
                )
            ]

        # Binary raster image (PNG/JPG/WebP) prepared for multimodal LLM vision analysis
        mime, _ = mimetypes.guess_type(safe_path.name)
        mime_type = mime or "image/png"
        b64 = base64.b64encode(raw_bytes).decode("ascii")
        return [
            IngestedArtifact(
                source_id=source_id,
                plugin_name=self.name,
                artifact_type="diagram",
                title=parsed.title or safe_path.name,
                content=parsed.caption or f"Architecture diagram image: {safe_path.name}",
                location=str(safe_path),
                mime_type=mime_type,
                metadata={
                    "format": ext.lstrip("."),
                    "size_bytes": len(raw_bytes),
                    "image_base64": b64,
                },
            )
        ]

    @staticmethod
    def _extract_svg_labels(svg_text: str) -> str:
        """Safely extract <text>, <tspan>, and <title> labels from SVG without resolving external entities."""
        if "<!ENTITY" in svg_text.upper() or "<!DOCTYPE" in svg_text.upper():
            # Defend against XXE / billion laughs by falling back to regex stripping
            matches = re.findall(r"<text[^>]*>(.*?)</text>", svg_text, flags=re.IGNORECASE | re.DOTALL)
            return "\n".join(re.sub(r"<[^>]+>", "", m).strip() for m in matches if m.strip())
        try:
            root = SafeElementTree.fromstring(svg_text)
        except Exception:
            return ""
        labels: List[str] = []
        for elem in root.iter():
            tag = elem.tag.rsplit("}", 1)[-1].lower()
            if tag in {"text", "tspan", "title", "desc"} and elem.text and elem.text.strip():
                labels.append(elem.text.strip())
        return "\n".join(dict.fromkeys(labels))
