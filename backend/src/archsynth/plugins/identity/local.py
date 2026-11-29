"""Built-in local database identity provider adapter."""

from __future__ import annotations

from typing import Any, Dict, Optional, Sequence, Type

from pydantic import BaseModel

from archsynth.domain.models import Role
from archsynth.plugins.base import DirectoryIdentity, IdentityProviderPlugin


class LocalDirectoryConfig(BaseModel):
    """Configuration for built-in local user store authentication."""


class LocalDirectoryAdapter(IdentityProviderPlugin):
    """Default local SQL-backed identity provider (passwords verified by AuthService)."""

    name = "local"
    display_name = "Local Account (Built-in)"
    description = "Authenticates users stored in ArchSynth's local encrypted database."
    config_model: Type[BaseModel] = LocalDirectoryConfig

    def authenticate(
        self,
        username_or_email: str,
        password: str,
        config: Optional[Dict[str, Any]] = None,
    ) -> Optional[DirectoryIdentity]:
        # Local password verification is handled directly by AuthService against Repository.
        return None

    def map_groups_to_role(
        self,
        groups: Sequence[str],
        config: Optional[Dict[str, Any]] = None,
    ) -> Role:
        lowered = {g.strip().lower() for g in groups}
        if lowered & {"admin", "superuser", "super_user"}:
            return Role.ADMIN
        if "architect" in lowered:
            return Role.ARCHITECT
        return Role.VIEWER
