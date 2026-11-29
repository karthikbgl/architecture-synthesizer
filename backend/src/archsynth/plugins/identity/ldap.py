"""Enterprise LDAP / Active Directory identity and RBAC group-mapping adapter."""

from __future__ import annotations

import importlib
import importlib.util
import os
from typing import Any, Callable, Dict, List, Optional, Sequence, Type

from pydantic import BaseModel, Field

from archsynth.domain.models import Role
from archsynth.plugins.base import DirectoryIdentity, IdentityProviderPlugin

LdapBindFn = Callable[["LdapDirectoryConfig", str, str], Optional[Dict[str, Any]]]


class LdapDirectoryConfig(BaseModel):
    """Configuration for LDAP / Active Directory authentication and group-to-RBAC mapping."""

    server_url: Optional[str] = Field(
        default_factory=lambda: os.getenv("ARCHSYNTH_LDAP_SERVER_URL") or None,
        description="LDAP or LDAPS server URI (e.g. ldaps://ldap.corp.internal:636).",
    )
    base_dn: str = Field(
        default_factory=lambda: os.getenv("ARCHSYNTH_LDAP_BASE_DN", "dc=corp,dc=internal"),
        description="Base Distinguished Name for user and group searches.",
    )
    user_dn_template: str = Field(
        default_factory=lambda: os.getenv(
            "ARCHSYNTH_LDAP_USER_DN_TEMPLATE",
            "uid={username},ou=people,dc=corp,dc=internal",
        ),
        description="DN template formatted with `{username}` (or UPN for Active Directory).",
    )
    use_ssl: bool = Field(default=True, description="Require TLS/LDAPS transport encryption.")
    email_domain_fallback: str = Field(
        default="corp.internal",
        description="Domain appended when directory entry omits a `mail` attribute.",
    )
    superuser_groups: List[str] = Field(
        default_factory=lambda: ["archsynth-superusers", "domain-admins", "cn=archsynth-superusers"],
        description="LDAP group names or DNs mapped to Super User (`admin`) role.",
    )
    architect_groups: List[str] = Field(
        default_factory=lambda: ["archsynth-architects", "enterprise-architects"],
        description="LDAP group names or DNs mapped to `architect` role.",
    )
    viewer_groups: List[str] = Field(
        default_factory=lambda: ["archsynth-viewers"],
        description="LDAP group names or DNs mapped to `viewer` role.",
    )
    default_role: Role = Field(
        default=Role.VIEWER,
        description="Fallback RBAC role when an authenticated directory user matches no configured group.",
    )


def detect_ldap3_sdk() -> bool:
    """Return True if the optional `ldap3` Python package is installed."""
    return importlib.util.find_spec("ldap3") is not None


def _group_matches(group: str, patterns: Sequence[str]) -> bool:
    norm_group = group.strip().lower()
    for pat in patterns:
        norm_pat = pat.strip().lower()
        if not norm_pat:
            continue
        if norm_group == norm_pat or norm_group.startswith(f"cn={norm_pat},") or norm_pat in norm_group:
            return True
    return False


def _default_ldap3_bind(cfg: LdapDirectoryConfig, username: str, password: str) -> Optional[Dict[str, Any]]:
    """Authenticate against a live LDAP/AD server using the optional `ldap3` package."""
    if not cfg.server_url or not detect_ldap3_sdk():
        return None
    ldap3: Any = importlib.import_module("ldap3")

    user_dn = cfg.user_dn_template.format(username=username)
    server = ldap3.Server(cfg.server_url, use_ssl=cfg.use_ssl)
    conn = ldap3.Connection(server, user=user_dn, password=password, auto_bind=False)
    if not conn.bind():
        return None
    try:
        conn.search(
            search_base=cfg.base_dn,
            search_filter=f"(|(uid={username})(mail={username})(sAMAccountName={username}))",
            attributes=["mail", "cn", "displayName", "memberOf"],
        )
        if not conn.entries:
            return {"username": username, "email": "", "full_name": username, "groups": [], "dn": user_dn}
        entry = conn.entries[0]
        raw_groups = getattr(entry, "memberOf", None)
        groups = [str(g) for g in raw_groups.values] if raw_groups is not None else []
        mail_attr = getattr(entry, "mail", None)
        name_attr = getattr(entry, "displayName", None) or getattr(entry, "cn", None)
        return {
            "username": username,
            "email": str(mail_attr.value) if mail_attr is not None and mail_attr.value else "",
            "full_name": str(name_attr.value) if name_attr is not None and name_attr.value else username,
            "groups": groups,
            "dn": str(entry.entry_dn),
        }
    finally:
        conn.unbind()


class LdapDirectoryAdapter(IdentityProviderPlugin):
    """Enterprise LDAP / Active Directory authentication and RBAC group-mapping adapter."""

    name = "ldap"
    display_name = "LDAP / Active Directory"
    description = (
        "Authenticates users via LDAPS/Active Directory bind and maps `memberOf` directory groups "
        "to ArchSynth RBAC roles (Super User / Architect / Viewer)."
    )
    config_model: Type[BaseModel] = LdapDirectoryConfig

    def __init__(self, bind_fn: Optional[LdapBindFn] = None) -> None:
        self._bind_fn: LdapBindFn = bind_fn or _default_ldap3_bind

    def map_groups_to_role(
        self,
        groups: Sequence[str],
        config: Optional[Dict[str, Any]] = None,
    ) -> Role:
        cfg = LdapDirectoryConfig.model_validate(config or {})
        if any(_group_matches(g, cfg.superuser_groups) for g in groups):
            return Role.ADMIN
        if any(_group_matches(g, cfg.architect_groups) for g in groups):
            return Role.ARCHITECT
        if any(_group_matches(g, cfg.viewer_groups) for g in groups):
            return Role.VIEWER
        return cfg.default_role

    def authenticate(
        self,
        username_or_email: str,
        password: str,
        config: Optional[Dict[str, Any]] = None,
    ) -> Optional[DirectoryIdentity]:
        cfg = LdapDirectoryConfig.model_validate(config or {})
        if not password or not username_or_email.strip():
            return None
        username = username_or_email.strip().split("@")[0]
        record = self._bind_fn(cfg, username, password)
        if record is None:
            return None
        groups = [str(g) for g in record.get("groups", []) if str(g).strip()]
        email = str(record.get("email") or "").strip().lower()
        if not email:
            email = (
                username_or_email.strip().lower()
                if "@" in username_or_email
                else f"{username.lower()}@{cfg.email_domain_fallback}"
            )
        return DirectoryIdentity(
            username=username,
            email=email,
            full_name=str(record.get("full_name") or username),
            role=self.map_groups_to_role(groups, config=cfg.model_dump()),
            groups=groups,
            provider=self.name,
            external_id=str(record.get("dn") or username),
        )

    def status(self, config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        cfg = LdapDirectoryConfig.model_validate(config or {})
        return {
            "provider": self.name,
            "sdk_installed": detect_ldap3_sdk(),
            "remote_configured": bool(cfg.server_url),
            "base_dn": cfg.base_dn,
            "use_ssl": cfg.use_ssl,
            "ready": bool(cfg.server_url),
        }
