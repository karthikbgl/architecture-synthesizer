"""Hardened document, diagram, and zipped local repository upload service."""

from __future__ import annotations

import io
import uuid
import zipfile
from pathlib import Path
from typing import Any, Dict

from archsynth.config import Settings
from archsynth.domain.errors import ValidationError
from archsynth.domain.models import Role, SourceRecord, UserRecord
from archsynth.plugins.sources.diagram import ALLOWED_DIAGRAM_EXTENSIONS
from archsynth.plugins.sources.document import ALLOWED_DOC_EXTENSIONS
from archsynth.services.auth_service import AuthService
from archsynth.services.project_service import ProjectService
from archsynth.services.source_service import SourceService
from archsynth.utils.files import PathSecurityError, sanitize_filename, validate_extension

ALLOWED_ARCHIVE_EXTENSIONS = (".zip",)
ALL_UPLOAD_EXTENSIONS = ALLOWED_DOC_EXTENSIONS + ALLOWED_DIAGRAM_EXTENSIONS + ALLOWED_ARCHIVE_EXTENSIONS
MAX_ZIP_EXTRACT_BYTES = 50 * 1024 * 1024
SKIPPED_ZIP_SEGMENTS = {".git", "node_modules", ".venv", "venv", "__pycache__", "__macosx"}


def _safe_extract_repo_zip(content_bytes: bytes, dest_dir: Path) -> None:
    """Safely extract a repository zip archive with Zip-Slip and zip-bomb size guards."""
    dest_root = dest_dir.resolve()
    dest_root.mkdir(parents=True, exist_ok=True)
    total_written = 0
    try:
        with zipfile.ZipFile(io.BytesIO(content_bytes)) as zf:
            for member in zf.infolist():
                if member.is_dir():
                    continue
                rel = Path(member.filename.lstrip("/"))
                if any(part.lower() in SKIPPED_ZIP_SEGMENTS or part == ".." for part in rel.parts):
                    continue
                target = (dest_root / rel).resolve()
                try:
                    target.relative_to(dest_root)
                except ValueError:
                    continue
                data = zf.read(member)
                total_written += len(data)
                if total_written > MAX_ZIP_EXTRACT_BYTES:
                    raise ValidationError("Uncompressed zip archive exceeds 50 MiB safety limit.")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
    except zipfile.BadZipFile as exc:
        raise ValidationError(f"Invalid zip archive: {exc}") from exc


class UploadService:
    """Validates, sanitizes, confines, and persists uploaded docs, diagrams, and zipped repos."""

    def __init__(
        self,
        projects: ProjectService,
        sources: SourceService,
        settings: Settings,
    ) -> None:
        self._projects = projects
        self._sources = sources
        self._settings = settings

    def save_uploaded_file(
        self,
        actor: UserRecord,
        project_id: str,
        filename: str,
        content_bytes: bytes,
        caption: str = "",
    ) -> SourceRecord:
        """Persist an uploaded document, diagram, or repo .zip safely and register it as a SourceRecord."""
        AuthService.require_roles(actor, [Role.ADMIN, Role.ARCHITECT])
        self._projects.get_project(actor, project_id)
        if len(content_bytes) > self._settings.max_upload_bytes:
            raise ValidationError(
                f"Uploaded file exceeds max limit of {self._settings.max_upload_bytes} bytes"
            )
        try:
            safe_name = sanitize_filename(filename)
            ext = validate_extension(safe_name, ALL_UPLOAD_EXTENSIONS)
        except PathSecurityError as exc:
            raise ValidationError(str(exc)) from exc

        upload_root = Path(self._settings.upload_dir).resolve() / project_id
        upload_root.mkdir(parents=True, exist_ok=True)

        if ext == ".zip":
            extract_dir = upload_root / f"repo_{uuid.uuid4().hex[:8]}"
            _safe_extract_repo_zip(content_bytes, extract_dir)
            return self._sources.attach_source(
                actor=actor,
                project_id=project_id,
                plugin_name="local_folder",
                label=caption.strip() or safe_name,
                config={"path": str(extract_dir)},
            )

        stored_path = upload_root / f"{uuid.uuid4().hex[:8]}_{safe_name}"
        stored_path.write_bytes(content_bytes)

        plugin_name = "diagram" if ext in ALLOWED_DIAGRAM_EXTENSIONS else "document"
        cfg: Dict[str, Any] = {"file_path": str(stored_path), "title": safe_name}
        if plugin_name == "diagram" and caption:
            cfg["caption"] = caption
        return self._sources.attach_source(
            actor=actor,
            project_id=project_id,
            plugin_name=plugin_name,
            label=safe_name,
            config=cfg,
        )
