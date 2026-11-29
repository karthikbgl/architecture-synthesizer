"""Enterprise OIDC / Okta / Microsoft Entra ID / Keycloak directory adapter."""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Sequence, Type

from pydantic import BaseModel, Field

from archsynth.domain.models import Role
from archsynth.plugins.base import DirectoryIdentity, IdentityProviderPlugin
from archsynth.utils.http import SafeHttpClient


class OidcDirectoryConfig(BaseModel):
    """Configuration for OIDC / Okta / Entra ID / Keycloak identity and group-claim RBAC."""

    issuer_url: Optional[str] = Field(
        default_factory=lambda: os.getenv("ARCHSYNTH_OIDC_ISSUER_URL") or None,
        description="OIDC issuer base URL (e.g. https://login.microsoftonline.com/<tenant>/v2.0).",
    )
    userinfo_endpoint: Optional[str] = Field(
        default_factory=lambda: os.getenv("ARCHSYNTH_OIDC_USERINFO_URL") or None,
        description="OIDC UserInfo endpoint URL for token verification and group claim lookup.",
    )
    client_id: Optional[str] = Field(
        default_factory=lambda: os.getenv("ARCHSYNTH_OIDC_CLIENT_ID") or None,
        description="Registered OIDC client identifier.",
    )
    groups_claim: str = Field(
        default="groups",
        description="JSON claim name carrying directory group memberships.",
    )
    superuser_groups: List[str] = Field(
        default_factory=lambda: ["archsynth-superusers", "platform-admins"],
        description="Directory group names mapped to Super User (`admin`) role.",
    )
    architect_groups: List[str] = Field(
        default_factory=lambda: ["archsynth-architects", "enterprise-architects"],
        description="Directory group names mapped to `architect` role.",
    )
    viewer_groups: List[str] = Field(
        default_factory=lambda: ["archsynth-viewers"],
        description="Directory group names mapped to `viewer` role.",
    )
    default_role: Role = Field(default=Role.VIEWER)


class OidcDirectoryAdapter(IdentityProviderPlugin):
    """OIDC / Okta / Entra ID / Keycloak directory adapter with group-claim RBAC mapping."""

    name = "oidc"
    display_name = "OIDC / Entra ID / Okta"
    description = (
        "Validates identity provider tokens against an OIDC UserInfo endpoint and maps directory "
        "`groups` claims to ArchSynth RBAC roles (Super User / Architect / Viewer)."
    )
    config_model: Type[BaseModel] = OidcDirectoryConfig

    def __init__(self, http_client: Optional[SafeHttpClient] = None) -> None:
        self._http = http_client or SafeHttpClient(
            timeout=15.0,
            allowed_private_hosts=["localhost", "127.0.0.1", "keycloak"],
        )

    def map_groups_to_role(
        self,
        groups: Sequence[str],
        config: Optional[Dict[str, Any]] = None,
    ) -> Role:
        cfg = OidcDirectoryConfig.model_validate(config or {})
        norm = {g.strip().lower() for g in groups if g.strip()}
        if norm & {g.strip().lower() for g in cfg.superuser_groups}:
            return Role.ADMIN
        if norm & {g.strip().lower() for g in cfg.architect_groups}:
            return Role.ARCHITECT
        if norm & {g.strip().lower() for g in cfg.viewer_groups}:
            return Role.VIEWER
        return cfg.default_role

    def authenticate(
        self,
        username_or_email: str,
        password: str,
        config: Optional[Dict[str, Any]] = None,
    ) -> Optional[DirectoryIdentity]:
        """Verify an OIDC access token (passed in `password`) against the configured UserInfo endpoint."""
        cfg = OidcDirectoryConfig.model_validate(config or {})
        endpoint = cfg.userinfo_endpoint or (
            f"{cfg.issuer_url.rstrip('/')}/userinfo" if cfg.issuer_url else None
        )
        if not endpoint or not password.strip():
            return None
        try:
            data = self._http.get_json(
                endpoint,
                headers={"Authorization": f"Bearer {password.strip()}", "Accept": "application/json"},
            )
        except Exception:
            return None
        if not isinstance(data, dict):
            return None
        email = str(data.get("email") or username_or_email).strip().lower()
        if "@" not in email:
            return None
        raw_groups = data.get(cfg.groups_claim) or []
        groups = [str(g) for g in raw_groups] if isinstance(raw_groups, list) else []
        return DirectoryIdentity(
            username=str(data.get("preferred_username") or email.split("@")[0]),
            email=email,
            full_name=str(data.get("name") or email),
            role=self.map_groups_to_role(groups, config=cfg.model_dump()),
            groups=groups,
            provider=self.name,
            external_id=str(data.get("sub") or email),
        )

    def status(self, config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        cfg = OidcDirectoryConfig.model_validate(config or {})
        return {
            "provider": self.name,
            "remote_configured": bool(cfg.userinfo_endpoint or cfg.issuer_url),
            "issuer_url": cfg.issuer_url,
            "ready": bool(cfg.userinfo_endpoint or cfg.issuer_url),
        }
