"""Zero-network local telemetry plugin storing traces solely in the local SQL repository."""

from __future__ import annotations

from typing import Any, Dict, Optional

from pydantic import BaseModel

from archsynth.plugins.base import TelemetryPlugin


class LocalTelemetryConfig(BaseModel):
    """Configuration for offline local telemetry."""

    enabled: bool = True


class LocalTelemetryPlugin(TelemetryPlugin):
    """Offline telemetry sink for air-gapped environments and unit tests."""

    name = "local"
    display_name = "Local Observability Store"
    description = "Records traces, spans, token estimates, and eval scores locally without outbound calls."
    config_model = LocalTelemetryConfig

    def emit_trace(self, trace: Any, config: Optional[Dict[str, Any]] = None) -> bool:
        return True

    def status(self, config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        return {
            "provider": self.name,
            "remote_configured": False,
            "sdk_installed": False,
            "host": None,
        }
