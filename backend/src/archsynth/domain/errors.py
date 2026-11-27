"""Typed domain and security exception hierarchy."""

from __future__ import annotations


class ArchSynthError(Exception):
    """Base application exception with HTTP status hint."""

    status_code: int = 500

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        if status_code is not None:
            self.status_code = status_code


class ValidationError(ArchSynthError):
    """Raised when user input or configuration fails domain validation."""

    status_code = 422


class AuthenticationError(ArchSynthError):
    """Raised when credentials or JWT tokens are invalid or missing."""

    status_code = 401


class AuthorizationError(ArchSynthError):
    """Raised when an authenticated actor lacks required RBAC permissions."""

    status_code = 403


class NotFoundError(ArchSynthError):
    """Raised when a requested resource does not exist."""

    status_code = 404


class ConflictError(ArchSynthError):
    """Raised when creating a duplicate resource or conflicting state."""

    status_code = 409


class PluginError(ArchSynthError):
    """Raised when plugin discovery, configuration, or execution fails."""

    status_code = 400
