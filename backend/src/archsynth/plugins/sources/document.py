"""Word (.docx), Markdown (.md), and plain-text document connector."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from docx import Document as DocxDocument
from pydantic import BaseModel, Field

from archsynth.domain.models import IngestedArtifact
from archsynth.plugins.base import SourcePlugin
from archsynth.utils.files import ensure_safe_path, validate_extension

ALLOWED_DOC_EXTENSIONS = (".docx", ".md", ".txt", ".rst")


class DocumentSourceConfig(BaseModel):
    """Configuration for ingesting Word, Markdown, or text architecture documents."""

    file_path: Optional[str] = Field(default=None, description="Path to .docx, .md, or .txt file")
    inline_content: Optional[str] = Field(default=None, description="Inline document text/markdown")
    title: str = Field(default="Architecture Document", description="Document title")


class DocumentSourcePlugin(SourcePlugin):
    """Extracts structured text and tables from Word (.docx), Markdown, and text files."""

    name = "document"
    display_name = "Word / Markdown Document"
    description = "Ingests Word (.docx), Markdown (.md), and plain-text architecture docs."
    config_model = DocumentSourceConfig

    def ingest(
        self,
        source_id: str,
        config: Dict[str, Any],
        context: Optional[Dict[str, Any]] = None,
    ) -> List[IngestedArtifact]:
        parsed = DocumentSourceConfig.model_validate(config)
        if parsed.inline_content:
            return [
                IngestedArtifact(
                    source_id=source_id,
                    plugin_name=self.name,
                    artifact_type="document",
                    title=parsed.title,
                    content=parsed.inline_content,
                    location="inline://document",
                )
            ]
        if not parsed.file_path:
            return []

        allowed_roots: List[Path] = (context or {}).get("allowed_local_roots", [Path(".").resolve()])
        safe_path = ensure_safe_path(parsed.file_path, allowed_roots)
        ext = validate_extension(safe_path.name, ALLOWED_DOC_EXTENSIONS)

        if ext == ".docx":
            content = self._read_docx(safe_path)
        else:
            content = safe_path.read_text(encoding="utf-8", errors="ignore")

        return [
            IngestedArtifact(
                source_id=source_id,
                plugin_name=self.name,
                artifact_type="document",
                title=parsed.title or safe_path.name,
                content=content,
                location=str(safe_path),
                metadata={"extension": ext},
            )
        ]

    @staticmethod
    def _read_docx(path: Path) -> str:
        doc = DocxDocument(str(path))
        parts: List[str] = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if cells:
                    parts.append(" | ".join(cells))
        return "\n".join(parts)
