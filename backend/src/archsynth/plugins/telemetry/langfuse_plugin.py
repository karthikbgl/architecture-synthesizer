"""Langfuse LLM observability & monitoring plugin (Ingestion API + optional SDK detection)."""

from __future__ import annotations

import base64
import importlib.util
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Type

from pydantic import BaseModel, Field

from archsynth.domain.templates import TraceRecord
from archsynth.plugins.base import TelemetryPlugin
from archsynth.utils.http import SafeHttpClient


class LangfuseTelemetryConfig(BaseModel):
    """Configuration for Langfuse Cloud or self-hosted Langfuse monitoring."""

    host: Optional[str] = Field(
        default_factory=lambda: os.getenv("ARCHSYNTH_LANGFUSE_HOST") or os.getenv("LANGFUSE_HOST") or None,
        description="Langfuse host URL (e.g. https://cloud.langfuse.com or http://localhost:3000)",
    )
    public_key: Optional[str] = Field(
        default_factory=lambda: (
            os.getenv("ARCHSYNTH_LANGFUSE_PUBLIC_KEY") or os.getenv("LANGFUSE_PUBLIC_KEY") or None
        ),
        description="Langfuse project public key (pk-lf-...)",
    )
    secret_key: Optional[str] = Field(
        default_factory=lambda: (
            os.getenv("ARCHSYNTH_LANGFUSE_SECRET_KEY") or os.getenv("LANGFUSE_SECRET_KEY") or None
        ),
        description="Langfuse project secret key (sk-lf-..., encrypted at rest)",
    )
    enabled: bool = Field(default=True, description="Enable outbound Langfuse trace ingestion.")


def detect_langfuse_sdk() -> bool:
    """Return True if the optional `langfuse` Python SDK is installed."""
    return importlib.util.find_spec("langfuse") is not None


class LangfuseTelemetryPlugin(TelemetryPlugin):
    """Forwards traces, LLM generations, spans, and eval scores to Langfuse Ingestion API."""

    name = "langfuse"
    display_name = "Langfuse Observability"
    description = (
        "Streams LLM generations, LangGraph/LangChain workflow spans, and ontology eval scores "
        "to Langfuse Cloud or self-hosted Langfuse via /api/public/ingestion."
    )
    config_model: Type[BaseModel] = LangfuseTelemetryConfig

    def __init__(self, http_client: Optional[SafeHttpClient] = None) -> None:
        self._http = http_client or SafeHttpClient(
            timeout=10.0,
            max_retries=1,
            allowed_private_hosts=["localhost", "127.0.0.1", "langfuse"],
        )

    def status(self, config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        cfg = LangfuseTelemetryConfig.model_validate(config or {})
        configured = bool(cfg.enabled and cfg.host and cfg.public_key and cfg.secret_key)
        return {
            "provider": self.name,
            "host": cfg.host,
            "remote_configured": configured,
            "sdk_installed": detect_langfuse_sdk(),
        }

    def emit_trace(self, trace: Any, config: Optional[Dict[str, Any]] = None) -> bool:
        """Emit Langfuse batch ingestion payload (trace-create, span/generation-create, score-create)."""
        cfg = LangfuseTelemetryConfig.model_validate(config or {})
        if not (cfg.enabled and cfg.host and cfg.public_key and cfg.secret_key):
            return False
        if not isinstance(trace, TraceRecord):
            return False

        now_iso = datetime.now(timezone.utc).isoformat()
        batch: List[Dict[str, Any]] = [
            {
                "id": f"evt-{uuid.uuid4().hex[:12]}",
                "type": "trace-create",
                "timestamp": now_iso,
                "body": {
                    "id": trace.id,
                    "name": trace.name,
                    "userId": trace.user_id,
                    "tags": trace.tags,
                    "metadata": {
                        **trace.metadata,
                        "project_id": trace.project_id,
                        "template_id": trace.template_id,
                        "orchestrator": trace.orchestrator,
                        "llm_provider": trace.llm_provider,
                    },
                },
            }
        ]
        for span in trace.spans:
            evt_type = "generation-create" if span.span_type == "generation" else "span-create"
            body: Dict[str, Any] = {
                "id": span.id,
                "traceId": trace.id,
                "name": span.name,
                "input": span.input_preview,
                "output": span.output_preview,
                "metadata": {**span.metadata, "latency_ms": span.latency_ms, "status": span.status},
            }
            if span.span_type == "generation":
                body["model"] = span.model or trace.llm_model or trace.llm_provider
                body["usage"] = {
                    "input": span.prompt_tokens,
                    "output": span.completion_tokens,
                    "total": span.prompt_tokens + span.completion_tokens,
                }
            batch.append(
                {
                    "id": f"evt-{uuid.uuid4().hex[:12]}",
                    "type": evt_type,
                    "timestamp": now_iso,
                    "body": body,
                }
            )
        for score in trace.scores:
            batch.append(
                {
                    "id": f"evt-{uuid.uuid4().hex[:12]}",
                    "type": "score-create",
                    "timestamp": now_iso,
                    "body": {
                        "id": f"scr-{uuid.uuid4().hex[:12]}",
                        "traceId": trace.id,
                        "name": score.name,
                        "value": score.value,
                        "comment": score.comment,
                    },
                }
            )

        creds = base64.b64encode(f"{cfg.public_key}:{cfg.secret_key}".encode()).decode("ascii")
        url = f"{cfg.host.rstrip('/')}/api/public/ingestion"
        try:
            self._http.post_json(
                url,
                headers={"Authorization": f"Basic {creds}", "Content-Type": "application/json"},
                json_body={"batch": batch},
            )
            return True
        except Exception:
            # Telemetry is best-effort and must never fail architecture synthesis
            return False
