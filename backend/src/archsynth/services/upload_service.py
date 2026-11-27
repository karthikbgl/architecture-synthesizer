"""Hardened document & diagram file upload service."""

from __future__ import annotations

import uuid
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

ALL_UPLOAD_EXTENSIONS = ALLOWED_DOC_EXTENSIONS + ALLOWED_DIAGRAM_EXTENSIONS


class UploadService:
    """Validates, sanitizes, confines, and persists uploaded Word, Markdown, and diagram files."""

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
        """Persist an uploaded document or diagram safely and register it as a SourceRecord."""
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
