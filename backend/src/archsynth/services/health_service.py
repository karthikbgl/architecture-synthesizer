"""System liveness, readiness, and plugin diagnostics service (12-Factor #9)."""

from __future__ import annotations

from typing import Any, Dict

from archsynth import __version__
from archsynth.plugins.registry import PluginRegistry
from archsynth.storage.base import Repository


class HealthService:
    """Evaluates liveness and backing-service readiness for orchestrators and probes."""

    def __init__(self, repo: Repository, registry: PluginRegistry) -> None:
        self._repo = repo
        self._registry = registry

    def liveness(self) -> Dict[str, str]:
        """Fast stateless liveness check."""
        return {"status": "alive", "version": __version__}

    def readiness(self) -> Dict[str, Any]:
        """Check database connectivity and loaded plugin counts."""
        db_ok = self._repo.health_check()
        plugin_counts = {cat: len(items) for cat, items in self._registry.list_descriptors().items()}
        return {
            "status": "ready" if db_ok else "degraded",
            "database": db_ok,
            "plugins": plugin_counts,
        }
