"""Authentication and RBAC user management endpoints."""

from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, status

from archsynth.api.deps import get_container, get_current_user
from archsynth.api.schemas import LoginRequest, RegisterRequest, TokenResponse, UpdateRoleRequest
from archsynth.container import AppContainer
from archsynth.domain.models import Role, UserPreferences, UserRecord
from archsynth.plugins.base import PluginDescriptor
from archsynth.services.audit_service import AuditEvent
from archsynth.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/providers", response_model=List[PluginDescriptor])
def list_identity_providers(
    container: AppContainer = Depends(get_container),
) -> List[PluginDescriptor]:
    """Return available identity/directory providers (Local, LDAP/AD, OIDC, BYO)."""
    return container.auth.list_identity_providers()


@router.post("/register", response_model=UserRecord, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    container: AppContainer = Depends(get_container),
) -> UserRecord:
    return container.auth.register(
        email=payload.email,
        full_name=payload.full_name,
        password=payload.password,
        role=payload.role,
    )


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    container: AppContainer = Depends(get_container),
) -> TokenResponse:
    user, token = container.auth.authenticate(
        payload.email,
        payload.password,
        provider=payload.provider,
        provider_config=payload.provider_config or None,
    )
    return TokenResponse(access_token=token, user=user)


@router.get("/me", response_model=UserRecord)
def me(current_user: UserRecord = Depends(get_current_user)) -> UserRecord:
    return current_user


@router.get("/me/preferences", response_model=UserPreferences)
def get_my_preferences(current_user: UserRecord = Depends(get_current_user)) -> UserPreferences:
    """Return the authenticated user's saved UI, persona, and diagram preferences."""
    return current_user.preferences


@router.patch("/me/preferences", response_model=UserRecord)
def update_my_preferences(
    payload: UserPreferences,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> UserRecord:
    """Persist per-user UI, persona, and diagram preferences."""
    return container.auth.update_preferences(current_user, payload)


@router.get("/users", response_model=List[UserRecord])
def list_users(
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> List[UserRecord]:
    return container.auth.list_users(current_user)


@router.patch("/users/{user_id}/role", response_model=UserRecord)
def update_user_role(
    user_id: str,
    payload: UpdateRoleRequest,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> UserRecord:
    return container.auth.update_role(current_user, user_id, payload.role)


@router.get("/audit", response_model=List[AuditEvent])
def list_audit_events(
    limit: int = 50,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> List[AuditEvent]:
    AuthService.require_roles(current_user, [Role.ADMIN])
    return container.audit.recent_events(limit=limit)
