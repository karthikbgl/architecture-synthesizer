"""FastAPI dependency injection helpers for container, authentication, and RBAC."""

from __future__ import annotations

from typing import Optional

from fastapi import Depends, Header, Request

from archsynth.container import AppContainer
from archsynth.domain.errors import AuthenticationError
from archsynth.domain.models import UserRecord


def get_container(request: Request) -> AppContainer:
    """Fetch initialized AppContainer from FastAPI app state."""
    return request.app.state.container  # type: ignore[no-any-return]


def get_current_user(
    authorization: Optional[str] = Header(default=None),
    container: AppContainer = Depends(get_container),
) -> UserRecord:
    """Authenticate Bearer JWT header and resolve the active UserRecord."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise AuthenticationError("Missing Bearer authentication token")
    token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise AuthenticationError("Empty Bearer authentication token")
    return container.auth.verify_token(token)
