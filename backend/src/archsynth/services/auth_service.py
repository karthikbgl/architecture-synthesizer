"""JWT Authentication and RBAC authorization service."""

from __future__ import annotations

import secrets
import uuid
from typing import Any, Dict, Iterable, List, Optional, Tuple

import jwt

from archsynth.config import Settings
from archsynth.domain.errors import (
    AuthenticationError,
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from archsynth.domain.models import Role, UserPreferences, UserRecord
from archsynth.plugins.base import DirectoryIdentity, PluginDescriptor
from archsynth.plugins.registry import PluginRegistry
from archsynth.storage.base import Repository
from archsynth.utils.crypto import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


class AuthService:
    """Handles local & directory (LDAP/OIDC/BYO) authentication, JIT provisioning, JWTs, and RBAC."""

    def __init__(
        self,
        repo: Repository,
        settings: Settings,
        registry: Optional[PluginRegistry] = None,
    ) -> None:
        self._repo = repo
        self._settings = settings
        self._registry = registry

    def ensure_bootstrap_accounts(self) -> None:
        """Seed development Super User and Architect accounts if not present (skipped in test/prod)."""
        if self._settings.env != "development":
            return
        seeds = [
            (
                self._settings.bootstrap_superuser_email,
                "ArchSynth Super User",
                self._settings.bootstrap_superuser_password,
                Role.ADMIN,
            ),
            (
                self._settings.bootstrap_architect_email,
                "Enterprise Architect",
                self._settings.bootstrap_architect_password,
                Role.ARCHITECT,
            ),
        ]
        for email, full_name, password, role in seeds:
            norm = email.strip().lower()
            if not norm or not password or self._repo.get_user_by_email(norm) is not None:
                continue
            self.register(
                email=norm,
                full_name=full_name,
                password=password,
                role=role,
                allow_admin_bootstrap=True,
            )

    def list_identity_providers(self) -> List[PluginDescriptor]:
        """Return all registered identity/directory providers for login UI selection."""
        if self._registry is None:
            return []
        return [adapter.describe() for adapter in self._registry.list_identities()]

    def register(
        self,
        email: str,
        full_name: str,
        password: str,
        role: Role = Role.ARCHITECT,
        allow_admin_bootstrap: bool = False,
    ) -> UserRecord:
        """Register a new user. Prevents privilege escalation to admin via self-registration."""
        normalized_email = email.strip().lower()
        if "@" not in normalized_email or len(normalized_email) < 5:
            raise ValidationError("Invalid email address")
        if self._repo.get_user_by_email(normalized_email) is not None:
            raise ConflictError(f"User with email {normalized_email!r} already exists")

        assigned_role = role
        if assigned_role == Role.ADMIN and not allow_admin_bootstrap:
            # First user in an empty database may bootstrap admin only when explicitly enabled
            existing_users = self._repo.list_users()
            if existing_users:
                raise AuthorizationError("Self-registration as admin is forbidden")

        try:
            pw_hash = hash_password(password)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

        user = UserRecord(
            id=f"usr-{uuid.uuid4().hex[:12]}",
            email=normalized_email,
            full_name=full_name.strip() or normalized_email,
            role=assigned_role,
        )
        return self._repo.create_user(user, pw_hash)

    def _provision_directory_user(self, identity: DirectoryIdentity) -> UserRecord:
        """JIT provision or sync an enterprise directory user's RBAC role into local storage."""
        normalized_email = identity.email.strip().lower()
        existing = self._repo.get_user_by_email(normalized_email)
        if existing is not None:
            user, _ = existing
            if not user.is_active:
                raise AuthenticationError("User account is inactive")
            if user.role != identity.role:
                updated = self._repo.update_user_role(user.id, identity.role)
                if updated is not None:
                    return updated
            return user

        user = UserRecord(
            id=f"usr-{uuid.uuid4().hex[:12]}",
            email=normalized_email,
            full_name=identity.full_name.strip() or normalized_email,
            role=identity.role,
        )
        # Directory-backed accounts cannot log in with an empty local password.
        random_secret = secrets.token_urlsafe(32)
        return self._repo.create_user(user, hash_password(random_secret))

    def authenticate(
        self,
        email: str,
        password: str,
        provider: Optional[str] = None,
        provider_config: Optional[Dict[str, Any]] = None,
    ) -> Tuple[UserRecord, str]:
        """Verify credentials via Local or Directory adapter (LDAP/OIDC/BYO) and return (User, JWT)."""
        active_provider = (provider or self._settings.default_identity_provider or "local").strip().lower()
        extra_claims: Dict[str, Any] = {"auth_provider": active_provider}

        if active_provider == "local":
            record = self._repo.get_user_by_email(email.strip().lower())
            if record is None:
                raise AuthenticationError("Invalid email or password")
            user, stored_hash = record
            if not user.is_active or not verify_password(password, stored_hash):
                raise AuthenticationError("Invalid email or password")
        else:
            if self._registry is None:
                raise AuthenticationError(f"Identity provider {active_provider!r} is not configured")
            adapter = self._registry.get_identity(active_provider)
            identity = adapter.authenticate(email, password, config=provider_config)
            if identity is None:
                raise AuthenticationError(f"Directory authentication failed for provider {active_provider!r}")
            user = self._provision_directory_user(identity)
            extra_claims["groups"] = identity.groups

        extra_claims["email"] = user.email
        token = create_access_token(
            subject=user.id,
            role=user.role.value,
            secret_key=self._settings.jwt_secret_key,
            algorithm=self._settings.jwt_algorithm,
            expire_minutes=self._settings.jwt_expire_minutes,
            extra_claims=extra_claims,
        )
        return user, token

    def verify_token(self, token: str) -> UserRecord:
        """Validate a Bearer JWT token and return the active UserRecord."""
        try:
            claims = decode_access_token(
                token,
                secret_key=self._settings.jwt_secret_key,
                algorithm=self._settings.jwt_algorithm,
            )
        except jwt.PyJWTError as exc:
            raise AuthenticationError(f"Invalid or expired token: {exc}") from exc

        user = self._repo.get_user_by_id(str(claims["sub"]))
        if user is None or not user.is_active:
            raise AuthenticationError("User account not found or inactive")
        return user

    @staticmethod
    def require_roles(user: UserRecord, allowed: Iterable[Role]) -> None:
        """Enforce RBAC role membership."""
        allowed_set = set(allowed)
        if user.role not in allowed_set:
            raise AuthorizationError(
                f"Role {user.role.value!r} lacks permission; required: {sorted(r.value for r in allowed_set)}"
            )

    def list_users(self, actor: UserRecord) -> List[UserRecord]:
        """Admin-only listing of registered users."""
        self.require_roles(actor, [Role.ADMIN])
        return self._repo.list_users()

    def update_role(self, actor: UserRecord, target_user_id: str, new_role: Role) -> UserRecord:
        """Admin-only role assignment."""
        self.require_roles(actor, [Role.ADMIN])
        updated = self._repo.update_user_role(target_user_id, new_role)
        if updated is None:
            raise NotFoundError(f"User {target_user_id!r} not found")
        return updated

    def update_preferences(self, actor: UserRecord, preferences: UserPreferences) -> UserRecord:
        """Persist per-user UI, persona, and diagram preferences for the authenticated user."""
        updated = self._repo.update_user_preferences(actor.id, preferences)
        if updated is None:
            raise NotFoundError(f"User {actor.id!r} not found")
        return updated

    def admin_update_user(
        self,
        actor: UserRecord,
        target_user_id: str,
        *,
        email: Optional[str] = None,
        full_name: Optional[str] = None,
        role: Optional[Role] = None,
        is_active: Optional[bool] = None,
        new_password: Optional[str] = None,
    ) -> UserRecord:
        """Super-Admin update for user email, name, role, active status, or password reset."""
        self.require_roles(actor, [Role.ADMIN])
        existing = self._repo.get_user_by_id(target_user_id)
        if existing is None:
            raise NotFoundError(f"User {target_user_id!r} not found")
        if target_user_id == actor.id and is_active is False:
            raise ValidationError("You cannot deactivate your own Super Admin account.")

        normalized_email: Optional[str] = None
        if email is not None:
            normalized_email = email.strip().lower()
            if "@" not in normalized_email or len(normalized_email) < 5:
                raise ValidationError("Invalid email address")
            owner = self._repo.get_user_by_email(normalized_email)
            if owner is not None and owner[0].id != target_user_id:
                raise ConflictError(f"User with email {normalized_email!r} already exists")

        pw_hash: Optional[str] = None
        if new_password:
            try:
                pw_hash = hash_password(new_password)
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc

        updated = self._repo.update_user_profile(
            target_user_id,
            email=normalized_email,
            full_name=full_name.strip() if full_name is not None else None,
            role=role,
            is_active=is_active,
            password_hash=pw_hash,
        )
        if updated is None:
            raise NotFoundError(f"User {target_user_id!r} not found")
        return updated

    def admin_delete_user(self, actor: UserRecord, target_user_id: str) -> None:
        """Super-Admin deletion of a user profile (prevents deleting own account)."""
        self.require_roles(actor, [Role.ADMIN])
        if target_user_id == actor.id:
            raise ValidationError("You cannot delete your own Super Admin account.")
        if not self._repo.delete_user(target_user_id):
            raise NotFoundError(f"User {target_user_id!r} not found")
