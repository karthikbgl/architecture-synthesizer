"""Langfuse observability, trace persistence, and dashboard aggregation service."""

from __future__ import annotations

import uuid
from typing import Any, Dict, List, Optional

from archsynth.config import Settings
from archsynth.domain.templates import ObservabilityDashboard, SpanRecord, TraceRecord, TraceScore
from archsynth.plugins.registry import PluginRegistry
from archsynth.storage.base import Repository


def estimate_tokens(text: str) -> int:
    """Fast heuristic token estimator (~4 chars per token) for offline & mock tracking."""
    return max(1, len(text) // 4) if text else 0


class TelemetryService:
    """Persists observability traces locally and forwards batches to Langfuse when configured."""

    def __init__(
        self,
        repo: Repository,
        registry: PluginRegistry,
        settings: Settings,
    ) -> None:
        self._repo = repo
        self._registry = registry
        self._settings = settings

    def _effective_config(self, overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        cfg: Dict[str, Any] = {
            "host": self._settings.langfuse_host,
            "public_key": self._settings.langfuse_public_key,
            "secret_key": self._settings.langfuse_secret_key,
            "enabled": True,
        }
        if overrides:
            for k, v in overrides.items():
                if v is not None and v != "":
                    cfg[k] = v
        return cfg

    def record_trace(
        self,
        name: str,
        project_id: Optional[str] = None,
        user_id: Optional[str] = None,
        template_id: Optional[str] = None,
        orchestrator: Optional[str] = None,
        llm_provider: Optional[str] = None,
        llm_model: Optional[str] = None,
        latency_ms: float = 0.0,
        status: str = "ok",
        spans: Optional[List[SpanRecord]] = None,
        scores: Optional[List[TraceScore]] = None,
        tags: Optional[List[str]] = None,
        metadata: Optional[Dict[str, Any]] = None,
        provider_override: Optional[str] = None,
        telemetry_config: Optional[Dict[str, Any]] = None,
    ) -> TraceRecord:
        span_list = list(spans or [])
        total_tokens = sum(s.prompt_tokens + s.completion_tokens for s in span_list)
        trace = TraceRecord(
            id=f"trc-{uuid.uuid4().hex[:12]}",
            name=name,
            project_id=project_id,
            user_id=user_id,
            template_id=template_id,
            orchestrator=orchestrator,
            llm_provider=llm_provider,
            llm_model=llm_model,
            status=status,
            latency_ms=round(latency_ms, 2),
            total_tokens=total_tokens,
            spans=span_list,
            scores=list(scores or []),
            tags=list(tags or []),
            metadata=dict(metadata or {}),
        )
        sink_name = provider_override or self._settings.default_telemetry_provider
        sink = self._registry.get_telemetry(sink_name)
        trace.langfuse_synced = sink.emit_trace(trace, config=self._effective_config(telemetry_config))
        return self._repo.save_trace(trace)

    def list_traces(self, project_id: Optional[str] = None, limit: int = 100) -> List[TraceRecord]:
        return self._repo.list_traces(project_id=project_id, limit=limit)

    def get_dashboard(self, project_id: Optional[str] = None, limit: int = 50) -> ObservabilityDashboard:
        """Compute Langfuse-style observability KPIs and recent trace breakdown."""
        traces = self._repo.list_traces(project_id=project_id, limit=limit)
        sink_name = self._settings.default_telemetry_provider
        sink = self._registry.get_telemetry(sink_name)
        status_info = sink.status(config=self._effective_config())

        total_traces = len(traces)
        total_generations = sum(sum(1 for s in t.spans if s.span_type == "generation") for t in traces)
        total_tokens = sum(t.total_tokens for t in traces)
        avg_latency = round(sum(t.latency_ms for t in traces) / total_traces, 2) if total_traces else 0.0
        error_count = sum(1 for t in traces if t.status != "ok")
        error_rate = round(error_count / total_traces, 4) if total_traces else 0.0

        score_buckets: Dict[str, List[float]] = {}
        by_provider: Dict[str, int] = {}
        by_template: Dict[str, int] = {}

        for tr in traces:
            if tr.llm_provider:
                by_provider[tr.llm_provider] = by_provider.get(tr.llm_provider, 0) + 1
            if tr.template_id:
                by_template[tr.template_id] = by_template.get(tr.template_id, 0) + 1
            for sc in tr.scores:
                score_buckets.setdefault(sc.name, []).append(sc.value)

        avg_scores = {name: round(sum(vals) / len(vals), 4) for name, vals in sorted(score_buckets.items())}

        return ObservabilityDashboard(
            telemetry_provider=sink_name,
            langfuse_host=status_info.get("host"),
            langfuse_configured=bool(status_info.get("remote_configured")),
            langfuse_sdk_installed=bool(status_info.get("sdk_installed")),
            total_traces=total_traces,
            total_generations=total_generations,
            total_tokens=total_tokens,
            avg_latency_ms=avg_latency,
            error_rate=error_rate,
            avg_scores=avg_scores,
            by_provider=by_provider,
            by_template=by_template,
            recent_traces=traces,
        )
