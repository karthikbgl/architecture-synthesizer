"""JWT Authentication and RBAC authorization service."""

from __future__ import annotations

import uuid
from typing import Iterable, List, Tuple

import jwt

from archsynth.config import Settings
from archsynth.domain.errors import (
    AuthenticationError,
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from archsynth.domain.models import Role, UserRecord
from archsynth.storage.base import Repository
from archsynth.utils.crypto import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


class AuthService:
    """Handles user registration, password authentication, JWT lifecycle, and RBAC checks."""

    def __init__(self, repo: Repository, settings: Settings) -> None:
        self._repo = repo
        self._settings = settings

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

    def authenticate(self, email: str, password: str) -> Tuple[UserRecord, str]:
        """Verify credentials and return (UserRecord, signed JWT access token)."""
        record = self._repo.get_user_by_email(email.strip().lower())
        if record is None:
            raise AuthenticationError("Invalid email or password")
        user, stored_hash = record
        if not user.is_active or not verify_password(password, stored_hash):
            raise AuthenticationError("Invalid email or password")
        token = create_access_token(
            subject=user.id,
            role=user.role.value,
            secret_key=self._settings.jwt_secret_key,
            algorithm=self._settings.jwt_algorithm,
            expire_minutes=self._settings.jwt_expire_minutes,
            extra_claims={"email": user.email},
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
