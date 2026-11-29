"""Authentication and RBAC user management endpoints."""

from __future__ import annotations

from typing import Any, Dict, List

from fastapi import APIRouter, Depends, status

from archsynth.api.deps import get_container, get_current_user
from archsynth.api.schemas import (
    AdminUpdateUserRequest,
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UpdateRoleRequest,
)
from archsynth.container import AppContainer
from archsynth.domain.models import Role, SystemRuntimeSettings, UserPreferences, UserRecord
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


@router.patch("/users/{user_id}", response_model=UserRecord)
def admin_update_user(
    user_id: str,
    payload: AdminUpdateUserRequest,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> UserRecord:
    """Super-Admin endpoint to edit user email, name, role, active status, or reset password."""
    return container.auth.admin_update_user(
        current_user,
        user_id,
        email=payload.email,
        full_name=payload.full_name,
        role=payload.role,
        is_active=payload.is_active,
        new_password=payload.password,
    )


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def admin_delete_user(
    user_id: str,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> None:
    """Super-Admin endpoint to delete a user profile."""
    container.auth.admin_delete_user(current_user, user_id)


@router.get("/audit", response_model=List[AuditEvent])
def list_audit_events(
    limit: int = 50,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> List[AuditEvent]:
    AuthService.require_roles(current_user, [Role.ADMIN])
    return container.audit.recent_events(limit=limit)


@router.get("/settings", response_model=SystemRuntimeSettings)
def get_system_settings(
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> SystemRuntimeSettings:
    """Return runtime system settings (e.g., whether Local Mode is enabled)."""
    _ = current_user
    return container.plugins.get_system_settings()


@router.patch("/settings", response_model=SystemRuntimeSettings)
def update_system_settings(
    payload: SystemRuntimeSettings,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> SystemRuntimeSettings:
    """Super-Admin-only toggle for Local Mode and LLM connectivity enforcement."""
    AuthService.require_roles(current_user, [Role.ADMIN])
    return container.plugins.update_system_settings(payload)


@router.post("/settings/test-llm")
def verify_llm_connectivity(
    payload: Dict[str, Any],
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> Dict[str, Any]:
    """Verify API key and connectivity to the configured LLM provider."""
    AuthService.require_roles(current_user, [Role.ADMIN])
    provider = str(payload.get("llm_provider") or "mock")
    raw_cfg = payload.get("llm_config")
    llm_cfg: Dict[str, Any] = dict(raw_cfg) if isinstance(raw_cfg, dict) else {}
    return container.plugins.test_llm_connection(provider, llm_cfg)
