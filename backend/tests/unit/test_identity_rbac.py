"""Unit tests for Super User vs Architect RBAC and pluggable LDAP / OIDC / BYO directory adapters."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

import pytest

from archsynth.config import Settings
from archsynth.container import AppContainer, build_container
from archsynth.domain.errors import AuthenticationError, AuthorizationError, NotFoundError
from archsynth.domain.models import Role, UserPreferences
from archsynth.plugins.base import DirectoryIdentity, IdentityProviderPlugin, PluginCategory
from archsynth.plugins.identity.ldap import LdapDirectoryAdapter, LdapDirectoryConfig
from archsynth.plugins.identity.oidc import OidcDirectoryAdapter
from archsynth.plugins.registry import build_default_registry
from archsynth.utils.http import SafeHttpClient


class _FakeOidcHttp(SafeHttpClient):
    """Deterministic HTTP double for OIDC / Entra ID / Okta UserInfo tests."""

    def __init__(self, payload: Optional[Dict[str, Any]] = None, fail: bool = False) -> None:
        super().__init__(timeout=5.0)
        self._payload = payload
        self._fail = fail

    def get_json(self, url: str, headers: Optional[Dict[str, str]] = None) -> Any:
        if self._fail:
            raise RuntimeError("oidc unreachable")
        return self._payload


class _CustomScimDirectoryAdapter(IdentityProviderPlugin):
    """Example BYO enterprise directory adapter (e.g. SCIM/FreeIPA)."""

    name = "scim_byo"
    display_name = "SCIM BYO Directory"
    description = "Custom enterprise directory adapter."

    def map_groups_to_role(self, groups: Any, config: Optional[Dict[str, Any]] = None) -> Role:
        return Role.ADMIN if "scim-root" in groups else Role.ARCHITECT

    def authenticate(
        self,
        username_or_email: str,
        password: str,
        config: Optional[Dict[str, Any]] = None,
    ) -> Optional[DirectoryIdentity]:
        if password != "scim-secret":  # nosec B105
            return None
        return DirectoryIdentity(
            username=username_or_email.split("@")[0],
            email=username_or_email,
            full_name="SCIM User",
            role=self.map_groups_to_role(["scim-root"]),
            groups=["scim-root"],
            provider=self.name,
        )


def test_registry_registers_identity_adapters_and_supports_byo() -> None:
    registry = build_default_registry(load_external_entry_points=False, custom_skill_dirs=[])
    names = {p.name for p in registry.list_identities()}
    assert names == {"local", "ldap", "oidc"}
    assert PluginCategory.IDENTITY.value in registry.list_descriptors()

    byo = _CustomScimDirectoryAdapter()
    registry.register(byo)
    assert registry.get_identity("scim_byo").name == "scim_byo"


def test_ldap_adapter_authenticates_and_maps_groups_to_rbac_roles() -> None:
    directory: Dict[str, Dict[str, Any]] = {
        "alice": {
            "username": "alice",
            "email": "alice@corp.io",
            "full_name": "Alice Super",
            "groups": ["cn=archsynth-superusers,ou=groups,dc=corp,dc=io"],
            "dn": "uid=alice,ou=people,dc=corp,dc=io",
        },
        "bob": {
            "username": "bob",
            "email": "bob@corp.io",
            "full_name": "Bob Architect",
            "groups": ["cn=enterprise-architects,ou=groups,dc=corp,dc=io"],
            "dn": "uid=bob,ou=people,dc=corp,dc=io",
        },
    }

    def fake_bind(cfg: LdapDirectoryConfig, username: str, password: str) -> Optional[Dict[str, Any]]:
        if password != "CorpPass123!":  # nosec B105
            return None
        return directory.get(username)

    ldap = LdapDirectoryAdapter(bind_fn=fake_bind)
    alice_id = ldap.authenticate("alice@corp.io", "CorpPass123!")
    assert alice_id is not None
    assert alice_id.role == Role.ADMIN
    assert alice_id.provider == "ldap"

    bob_id = ldap.authenticate("bob", "CorpPass123!")
    assert bob_id is not None
    assert bob_id.role == Role.ARCHITECT

    assert ldap.authenticate("alice", "wrong-pass") is None
    assert ldap.status({"server_url": "ldaps://ldap.corp.io:636"})["remote_configured"] is True


def test_oidc_adapter_maps_entra_okta_groups_and_handles_errors() -> None:
    oidc = OidcDirectoryAdapter(
        http_client=_FakeOidcHttp(
            payload={
                "sub": "oid-123",
                "email": "carol@corp.io",
                "name": "Carol OIDC",
                "groups": ["platform-admins"],
            }
        )
    )
    identity = oidc.authenticate(
        "carol@corp.io",
        "eyJ-oidc-token",
        config={"issuer_url": "https://login.microsoftonline.com/tenant/v2.0"},
    )
    assert identity is not None
    assert identity.role == Role.ADMIN
    assert identity.groups == ["platform-admins"]

    failing_oidc = OidcDirectoryAdapter(http_client=_FakeOidcHttp(fail=True))
    assert (
        failing_oidc.authenticate("carol@corp.io", "token", config={"issuer_url": "https://idp.corp.io"})
        is None
    )


def test_jit_directory_provisioning_role_sync_and_superuser_vs_architect_rbac(
    container: AppContainer,
) -> None:
    group_state = {"groups": ["cn=archsynth-superusers,ou=groups,dc=corp,dc=io"]}

    def fake_bind(cfg: LdapDirectoryConfig, username: str, password: str) -> Optional[Dict[str, Any]]:
        if password != "LdapPass123!":  # nosec B105
            return None
        return {
            "username": username,
            "email": f"{username}@corp.io",
            "full_name": f"{username.title()} LDAP",
            "groups": list(group_state["groups"]),
            "dn": f"uid={username},ou=people,dc=corp,dc=io",
        }

    container.registry.register(LdapDirectoryAdapter(bind_fn=fake_bind))

    # First LDAP login provisions user as Super User (admin)
    super_user, _ = container.auth.authenticate("dana@corp.io", "LdapPass123!", provider="ldap")
    assert super_user.role == Role.ADMIN
    assert len(container.auth.list_users(super_user)) >= 1

    # When LDAP group is downgraded to architect, next login syncs RBAC role immediately!
    group_state["groups"] = ["cn=archsynth-architects,ou=groups,dc=corp,dc=io"]
    architect_user, _ = container.auth.authenticate("dana@corp.io", "LdapPass123!", provider="ldap")
    assert architect_user.id == super_user.id
    assert architect_user.role == Role.ARCHITECT

    # Architect cannot access Super User-only user listing
    with pytest.raises(AuthorizationError):
        container.auth.list_users(architect_user)

    # Invalid directory credentials raise AuthenticationError
    with pytest.raises(AuthenticationError):
        container.auth.authenticate("dana@corp.io", "wrong", provider="ldap")


def test_development_bootstrap_seeds_superuser_and_architect(tmp_path: Path) -> None:
    settings = Settings(
        env="development",
        database_url=f"sqlite:///{tmp_path / 'dev_rbac.db'}",
        allowed_local_roots=[str(tmp_path)],
    )
    dev_container = build_container(settings=settings)
    su, _ = dev_container.auth.authenticate(
        settings.bootstrap_superuser_email, settings.bootstrap_superuser_password
    )
    arch, _ = dev_container.auth.authenticate(
        settings.bootstrap_architect_email, settings.bootstrap_architect_password
    )
    assert su.role == Role.ADMIN
    assert arch.role == Role.ARCHITECT
    assert len(dev_container.auth.list_identity_providers()) == 3


def test_project_soft_delete_restricted_to_superuser(container: AppContainer) -> None:
    su = container.auth.register("su-del@test.io", "Super", "Password123!", Role.ADMIN)
    arch = container.auth.register("arch-del@test.io", "Arch", "Password123!", Role.ARCHITECT)
    viewer = container.auth.register("view-del@test.io", "Viewer", "Password123!", Role.VIEWER)

    project = container.projects.create_project(arch, "Core Payments", "Owned by architect")

    # Architect (even owner) and Viewer are forbidden from deleting projects
    with pytest.raises(AuthorizationError):
        container.projects.delete_project(arch, project.id)
    with pytest.raises(AuthorizationError):
        container.projects.delete_project(viewer, project.id)

    # Super User can soft-delete the project
    container.projects.delete_project(su, project.id)

    # Soft-deleted project is hidden from normal list & get
    assert all(p.id != project.id for p in container.projects.list_projects(su))
    with pytest.raises(NotFoundError):
        container.projects.get_project(su, project.id)

    # Soft-deleted row is preserved in SQLite with deleted_at and deleted_by (never hard-deleted!)
    preserved = container.repo.projects.get(project.id, include_deleted=True)
    assert preserved is not None
    assert preserved[0].deleted_at is not None
    assert preserved[0].deleted_by == su.id

    # Re-deleting an already soft-deleted project raises NotFoundError
    with pytest.raises(NotFoundError):
        container.projects.delete_project(su, project.id)


def test_per_user_preferences_are_persisted_and_isolated_by_user(container: AppContainer) -> None:
    alice = container.auth.register("alice-pref@test.io", "Alice", "Password123!", Role.ARCHITECT)
    container.auth.register("bob-pref@test.io", "Bob", "Password123!", Role.VIEWER)

    assert alice.preferences.default_lens == "solution_architect"
    assert alice.preferences.theme == "light"

    updated_alice = container.auth.update_preferences(
        alice,
        UserPreferences(
            theme="dark",
            ui_density="compact",
            default_lens="security_architect",
            default_diagram_framework="finos_calm",
            default_visualizer_3d="mindwalk",
            default_output_target="calm",
            default_output_format="yaml",
            show_chat_dock_by_default=False,
        ),
    )
    assert updated_alice.preferences.theme == "dark"
    assert updated_alice.preferences.default_lens == "security_architect"
    assert updated_alice.preferences.show_chat_dock_by_default is False

    # Re-authenticate to verify DB persistence across sessions and isolation from Bob
    reloaded_alice, _ = container.auth.authenticate("alice-pref@test.io", "Password123!")
    assert reloaded_alice.preferences.default_lens == "security_architect"
    assert reloaded_alice.preferences.ui_density == "compact"

    reloaded_bob, _ = container.auth.authenticate("bob-pref@test.io", "Password123!")
    assert reloaded_bob.preferences.default_lens == "solution_architect"
    assert reloaded_bob.preferences.theme == "light"
