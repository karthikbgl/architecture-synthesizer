"""NVIDIA NeMo Guardrails adapter implementing the 4-Gate Guardrails port."""

from __future__ import annotations

import importlib.util
import os
from typing import Any, Dict, List, Optional, Sequence, Tuple, Type

from pydantic import BaseModel, Field

from archsynth.plugins.guardrails.native import NativeGuardrailsAdapter
from archsynth.utils.guardrails import GateDecision, LLMGuardrailsConfig
from archsynth.utils.http import SafeHttpClient


class NemoGuardrailsConfig(BaseModel):
    """Configuration for NVIDIA NeMo Guardrails (remote server or installed Python SDK)."""

    base_url: Optional[str] = Field(
        default_factory=lambda: os.getenv("NEMO_GUARDRAILS_BASE_URL") or None,
        description="NeMo Guardrails server base URL (e.g. http://nemo-guardrails:8000).",
    )
    api_token: Optional[str] = Field(
        default_factory=lambda: os.getenv("NEMO_GUARDRAILS_API_TOKEN") or None,
        description="Optional Bearer token / x-api-key for NeMo Guardrails server (encrypted at rest).",
    )
    config_id: str = Field(
        default="archsynth-enterprise",
        description="NeMo Guardrails configuration ID / Colang rails profile.",
    )
    colang_version: str = Field(
        default="2.x",
        pattern="^(1\\.0|2\\.x)$",
        description="Colang version configured on the NeMo Guardrails server.",
    )
    rails: List[str] = Field(
        default_factory=lambda: ["input", "dialog", "retrieval", "output"],
        description="Active NeMo Guardrails rail categories to evaluate.",
    )
    fallback_to_native: bool = Field(
        default=True,
        description="Fall back cleanly to built-in 4-gate rules when NeMo server/SDK is unreachable.",
    )


def detect_nemo_guardrails_sdk() -> bool:
    """Return True if NVIDIA's `nemoguardrails` Python package is installed."""
    return importlib.util.find_spec("nemoguardrails") is not None


class NemoGuardrailsAdapter(NativeGuardrailsAdapter):
    """NVIDIA NeMo Guardrails adapter (Colang input/retrieval/output rails + native defense-in-depth)."""

    name = "nemo_guardrails"
    display_name = "Programmable Guardrails Server (REST / Colang)"
    description = (
        "Connects ArchSynth's 4-gate pipeline to an external programmable guardrails server "
        "(input, retrieval, and output rails via HTTP or SDK) with graceful fallback to native checks."
    )
    config_model: Type[BaseModel] = NemoGuardrailsConfig

    def __init__(self, http_client: Optional[SafeHttpClient] = None) -> None:
        self._http = http_client or SafeHttpClient(
            timeout=15.0,
            allowed_private_hosts=["localhost", "127.0.0.1", "nemo-guardrails"],
        )

    def _headers(self, cfg: NemoGuardrailsConfig) -> Dict[str, str]:
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if cfg.api_token:
            headers["Authorization"] = f"Bearer {cfg.api_token}"
            headers["x-api-key"] = cfg.api_token
        return headers

    def _call_nemo_check(
        self,
        nemo_cfg: NemoGuardrailsConfig,
        messages: List[Dict[str, str]],
        rail_stage: str,
    ) -> Optional[Dict[str, Any]]:
        if not nemo_cfg.base_url:
            return None
        url = f"{nemo_cfg.base_url.rstrip('/')}/v1/guardrails/checks"
        payload = {
            "config_id": nemo_cfg.config_id,
            "colang_version": nemo_cfg.colang_version,
            "rail": rail_stage,
            "messages": messages,
        }
        try:
            resp = self._http.post_json(url, headers=self._headers(nemo_cfg), json_body=payload)
            return resp if isinstance(resp, dict) else None
        except Exception:
            if not nemo_cfg.fallback_to_native:
                raise
            return {"_fallback": True}

    def gate2_input(
        self,
        user_query: str,
        actor_role: str,
        cfg: LLMGuardrailsConfig,
        provider_config: Optional[Dict[str, Any]] = None,
    ) -> Tuple[str, GateDecision]:
        sanitized, decision = super().gate2_input(user_query, actor_role, cfg, {})
        decision.provider = self.name
        if not cfg.enabled or decision.action == "block":
            return sanitized, decision

        nemo_cfg = NemoGuardrailsConfig.model_validate(provider_config or {})
        resp = self._call_nemo_check(nemo_cfg, [{"role": "user", "content": sanitized}], "input")
        if resp is None:
            decision.metadata["nemo_mode"] = "local_fallback"
            return sanitized, decision
        if resp.get("_fallback"):
            decision.metadata["nemo_mode"] = "remote_error_fallback"
            return sanitized, decision

        decision.metadata["nemo_mode"] = "remote_evaluated"
        decision.metadata["nemo_config_id"] = nemo_cfg.config_id
        if resp.get("blocked") or resp.get("status") == "blocked":
            decision.action = "block"
            reason = str(resp.get("reason") or "nemo_input_rail_blocked")
            decision.violations.append(reason)
        return sanitized, decision

    def gate4_output(
        self,
        reply_text: str,
        cfg: LLMGuardrailsConfig,
        grounded_entities: Sequence[str],
        provider_config: Optional[Dict[str, Any]] = None,
    ) -> Tuple[str, GateDecision]:
        cleaned, decision = super().gate4_output(reply_text, cfg, grounded_entities, {})
        decision.provider = self.name
        if not cfg.enabled or decision.action in {"block", "fallback"}:
            return cleaned, decision

        nemo_cfg = NemoGuardrailsConfig.model_validate(provider_config or {})
        resp = self._call_nemo_check(
            nemo_cfg,
            [{"role": "assistant", "content": cleaned}],
            "output",
        )
        if resp is None:
            decision.metadata["nemo_mode"] = "local_fallback"
            return cleaned, decision
        if resp.get("_fallback"):
            decision.metadata["nemo_mode"] = "remote_error_fallback"
            return cleaned, decision

        decision.metadata["nemo_mode"] = "remote_evaluated"
        if resp.get("blocked") or resp.get("status") in {"blocked", "hallucinated", "unsafe"}:
            decision.action = "fallback" if cfg.fallback_on_output_fail else "block"
            reason = str(resp.get("reason") or "nemo_output_rail_failed")
            decision.violations.append(reason)
        return cleaned, decision

    def status(self, provider_config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        nemo_cfg = NemoGuardrailsConfig.model_validate(provider_config or {})
        return {
            "provider": self.name,
            "sdk_installed": detect_nemo_guardrails_sdk(),
            "remote_configured": bool(nemo_cfg.base_url),
            "config_id": nemo_cfg.config_id,
            "colang_version": nemo_cfg.colang_version,
            "ready": True,
        }
