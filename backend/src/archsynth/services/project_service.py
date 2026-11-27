"""Project lifecycle and per-project plug-and-play configuration service."""

from __future__ import annotations

import uuid
from typing import List, Optional

from archsynth.domain.errors import AuthorizationError, NotFoundError
from archsynth.domain.models import ProjectConfig, ProjectRecord, Role, UserRecord, utc_now
from archsynth.services.audit_service import AuditService
from archsynth.services.auth_service import AuthService
from archsynth.services.plugin_service import PluginCatalogService
from archsynth.services.secret_service import SecretService
from archsynth.storage.base import Repository


class ProjectService:
    """Manages projects, encrypted per-project plugin configuration, and RBAC ownership."""

    def __init__(
        self,
        repo: Repository,
        plugins: PluginCatalogService,
        secrets: SecretService,
        audit: AuditService,
    ) -> None:
        self._repo = repo
        self._plugins = plugins
        self._secrets = secrets
        self._audit = audit

    def _hydrate(self, stub: ProjectRecord, encrypted_cfg: str, mask: bool = True) -> ProjectRecord:
        raw_cfg = self._secrets.decrypt_config(encrypted_cfg, mask=mask)
        stub.config = ProjectConfig.model_validate(raw_cfg)
        return stub

    def create_project(
        self,
        actor: UserRecord,
        name: str,
        description: str = "",
        config: Optional[ProjectConfig] = None,
    ) -> ProjectRecord:
        AuthService.require_roles(actor, [Role.ADMIN, Role.ARCHITECT])
        cfg = self._plugins.validate_project_config(config or ProjectConfig())
        project = ProjectRecord(
            id=f"prj-{uuid.uuid4().hex[:12]}",
            name=name.strip(),
            description=description.strip(),
            owner_id=actor.id,
            config=cfg,
        )
        encrypted = self._secrets.encrypt_config(cfg.model_dump())
        created = self._repo.create_project(project, encrypted)
        self._audit.record(
            action="project.create",
            actor_id=actor.id,
            actor_email=actor.email,
            resource_type="project",
            resource_id=created.id,
            details={"name": created.name, "output_target": cfg.output_target},
        )
        return self._mask_project(created)

    def list_projects(self, actor: UserRecord) -> List[ProjectRecord]:
        rows = self._repo.list_projects()
        return [self._hydrate(stub, enc, mask=True) for stub, enc in rows]

    def get_project(self, actor: UserRecord, project_id: str, include_secrets: bool = False) -> ProjectRecord:
        record = self._repo.get_project(project_id)
        if record is None:
            raise NotFoundError(f"Project {project_id!r} not found")
        stub, enc = record
        return self._hydrate(stub, enc, mask=not include_secrets)

    def update_project(
        self,
        actor: UserRecord,
        project_id: str,
        name: Optional[str] = None,
        description: Optional[str] = None,
        config: Optional[ProjectConfig] = None,
    ) -> ProjectRecord:
        AuthService.require_roles(actor, [Role.ADMIN, Role.ARCHITECT])
        existing = self.get_project(actor, project_id, include_secrets=True)
        if actor.role != Role.ADMIN and existing.owner_id != actor.id:
            raise AuthorizationError("Only the project owner or an admin may update this project")

        updated_cfg = existing.config
        if config is not None:
            merged = self._secrets.merge_preserving_masked(existing.config.model_dump(), config.model_dump())
            updated_cfg = self._plugins.validate_project_config(ProjectConfig.model_validate(merged))

        existing.name = name.strip() if name else existing.name
        existing.description = description.strip() if description is not None else existing.description
        existing.config = updated_cfg
        existing.updated_at = utc_now()
        encrypted = self._secrets.encrypt_config(updated_cfg.model_dump())
        self._repo.update_project(existing, encrypted)
        self._audit.record(
            action="project.update",
            actor_id=actor.id,
            actor_email=actor.email,
            resource_type="project",
            resource_id=project_id,
        )
        return self._mask_project(existing)

    def delete_project(self, actor: UserRecord, project_id: str) -> None:
        AuthService.require_roles(actor, [Role.ADMIN, Role.ARCHITECT])
        existing = self.get_project(actor, project_id)
        if actor.role != Role.ADMIN and existing.owner_id != actor.id:
            raise AuthorizationError("Only the project owner or an admin may delete this project")
        if not self._repo.delete_project(project_id):
            raise NotFoundError(f"Project {project_id!r} not found")
        self._audit.record(
            action="project.delete",
            actor_id=actor.id,
            actor_email=actor.email,
            resource_type="project",
            resource_id=project_id,
        )

    def _mask_project(self, project: ProjectRecord) -> ProjectRecord:
        copy = project.model_copy(deep=True)
        copy.config = ProjectConfig.model_validate(self._secrets.mask(copy.config.model_dump()))
        return copy
