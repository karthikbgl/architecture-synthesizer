"""Structured security & governance audit trail service."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from archsynth.utils.logging import get_logger, redact_dict

logger = get_logger("archsynth.audit")


class AuditEvent(BaseModel):
    """Immutable audit log record for security-sensitive operations."""

    action: str
    actor_id: str
    actor_email: str
    resource_type: str
    resource_id: str = ""
    details: Dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AuditService:
    """Records redacted security audit events to 12-Factor structured logs and ring buffer."""

    def __init__(self, max_recent: int = 500) -> None:
        self._max_recent = max_recent
        self._recent: List[AuditEvent] = []

    def record(
        self,
        action: str,
        actor_id: str,
        actor_email: str,
        resource_type: str,
        resource_id: str = "",
        details: Optional[Dict[str, Any]] = None,
    ) -> AuditEvent:
        """Emit a secret-redacted audit event."""
        safe_details = redact_dict(details or {})
        event = AuditEvent(
            action=action,
            actor_id=actor_id,
            actor_email=actor_email,
            resource_type=resource_type,
            resource_id=resource_id,
            details=safe_details,
        )
        self._recent.append(event)
        if len(self._recent) > self._max_recent:
            self._recent = self._recent[-self._max_recent :]
        logger.info(
            "audit_event",
            action=action,
            actor_id=actor_id,
            resource_type=resource_type,
            resource_id=resource_id,
            details=safe_details,
        )
        return event

    def recent_events(self, limit: int = 50) -> List[AuditEvent]:
        """Return most recent audit events (newest first)."""
        return list(reversed(self._recent[-max(1, limit) :]))
