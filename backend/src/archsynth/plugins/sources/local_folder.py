"""Local folder source code connector with strict path traversal and size guards."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from pydantic import BaseModel, Field

from archsynth.domain.models import IngestedArtifact
from archsynth.plugins.base import SourcePlugin
from archsynth.utils.files import ensure_safe_path, read_limited_bytes

DEFAULT_CODE_EXTENSIONS: Set[str] = {
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".java",
    ".go",
    ".rs",
    ".sql",
    ".prisma",
    ".proto",
    ".graphql",
    ".gql",
    ".tf",
    ".yml",
    ".yaml",
    ".json",
    ".toml",
    ".md",
}
DEFAULT_SPECIAL_FILES: Set[str] = {
    "Dockerfile",
    "docker-compose.yml",
    "docker-compose.yaml",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "go.mod",
    "Cargo.toml",
    "Chart.yaml",
}
IGNORED_DIRS: Set[str] = {
    ".git",
    ".github",
    ".gitlab",
    ".circleci",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "dist",
    "build",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
}


class LocalFolderSourceConfig(BaseModel):
    """Configuration for scanning a local source code repository directory."""

    path: str = Field(..., description="Path to local repository directory (within allowed roots)")
    max_files: int = Field(
        default=0,
        ge=0,
        le=50000,
        description="Maximum files to read (0 = read entire repository).",
    )
    max_file_bytes: int = Field(default=512 * 1024, ge=1024, le=5 * 1024 * 1024)
    include_extensions: List[str] = Field(
        default_factory=lambda: sorted(DEFAULT_CODE_EXTENSIONS),
        description="File extensions to ingest.",
    )


class LocalFolderSourcePlugin(SourcePlugin):
    """Safely scans a local source code directory for manifests, code, and docs."""

    name = "local_folder"
    display_name = "Local Source Folder"
    description = "Reads source code, IaC, and manifests from a local filesystem directory."
    config_model = LocalFolderSourceConfig

    def ingest(
        self,
        source_id: str,
        config: Dict[str, Any],
        context: Optional[Dict[str, Any]] = None,
    ) -> List[IngestedArtifact]:
        parsed = LocalFolderSourceConfig.model_validate(config)
        allowed_roots: List[Path] = (context or {}).get("allowed_local_roots", [Path(".").resolve()])
        root_dir = ensure_safe_path(parsed.path, allowed_roots)
        if not root_dir.exists() or not root_dir.is_dir():
            raise ValueError(f"Directory does not exist: {parsed.path}")

        allowed_exts = {
            ext.lower() if ext.startswith(".") else f".{ext.lower()}" for ext in parsed.include_extensions
        }
        artifacts: List[IngestedArtifact] = []
        limit = parsed.max_files if parsed.max_files > 0 else 50000
        for file_path in sorted(root_dir.rglob("*")):
            if len(artifacts) >= limit:
                break
            if any(part in IGNORED_DIRS for part in file_path.parts):
                continue
            if not file_path.is_file():
                continue
            if file_path.suffix.lower() not in allowed_exts and file_path.name not in DEFAULT_SPECIAL_FILES:
                continue
            if file_path.stat().st_size > parsed.max_file_bytes:
                continue
            raw_bytes = read_limited_bytes(file_path, parsed.max_file_bytes)
            text_content = raw_bytes.decode("utf-8", errors="ignore")
            rel = str(file_path.relative_to(root_dir))
            artifact_type = "document" if file_path.suffix.lower() == ".md" else "code"
            artifacts.append(
                IngestedArtifact(
                    source_id=source_id,
                    plugin_name=self.name,
                    artifact_type=artifact_type,
                    title=rel,
                    content=text_content,
                    location=str(file_path),
                    metadata={"extension": file_path.suffix.lower(), "relative_path": rel},
                )
            )
        return artifacts
