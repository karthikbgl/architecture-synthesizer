"""Meta Llama Guard adapter implementing the 4-Gate Guardrails port."""

from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple, Type

from pydantic import BaseModel, Field

from archsynth.plugins.guardrails.native import NativeGuardrailsAdapter
from archsynth.utils.guardrails import GateDecision, LLMGuardrailsConfig
from archsynth.utils.http import SafeHttpClient

LLAMA_CATEGORY_RE = re.compile(r"\bS(?:1[0-4]|[1-9])\b")


class LlamaGuardConfig(BaseModel):
    """Configuration for Meta Llama Guard 3/4 via Ollama, vLLM, Together, or OpenAI-compatible endpoint."""

    endpoint_url: Optional[str] = Field(
        default_factory=lambda: os.getenv("LLAMA_GUARD_ENDPOINT_URL") or None,
        description="OpenAI-compatible /v1/chat/completions or Ollama /api/generate safety endpoint.",
    )
    api_key: Optional[str] = Field(
        default_factory=lambda: os.getenv("LLAMA_GUARD_API_KEY") or None,
        description="Optional Bearer API key for hosted Llama Guard endpoint (encrypted at rest).",
    )
    model: str = Field(
        default="meta-llama/Llama-Guard-3-8B",
        description="Llama Guard model identifier (e.g. meta-llama/Llama-Guard-3-8B or llama-guard3).",
    )
    blocked_categories: List[str] = Field(
        default_factory=lambda: ["S1", "S2", "S3", "S4", "S6", "S7", "S8", "S9", "S10", "S11", "S12"],
        description="MLCommons/Llama Guard hazard categories (S1-S14) that trigger blocking.",
    )
    fallback_to_native: bool = Field(
        default=True,
        description="Fall back cleanly to built-in 4-gate rules when Llama Guard endpoint is unreachable.",
    )


def parse_llama_guard_verdict(raw_output: str) -> Tuple[bool, List[str]]:
    """Parse canonical Llama Guard output (`safe` vs `unsafe\\nS1,S2`) into (is_safe, categories)."""
    cleaned = raw_output.strip()
    first_line = cleaned.splitlines()[0].strip().lower() if cleaned else "safe"
    if first_line.startswith("unsafe"):
        cats = sorted(set(LLAMA_CATEGORY_RE.findall(cleaned)))
        return False, cats or ["UNSPECIFIED"]
    return True, []


class LlamaGuardAdapter(NativeGuardrailsAdapter):
    """Meta Llama Guard safety classifier adapter for Gate 2 (Input) and Gate 4 (Output)."""

    name = "llama_guard"
    display_name = "Safety Classifier Guardrails (OpenAI-Compatible)"
    description = (
        "Connects ArchSynth's 4-gate pipeline to a safety classifier model (via local or OpenAI-compatible "
        "inference API) to classify prompt and response safety across standard risk categories."
    )
    config_model: Type[BaseModel] = LlamaGuardConfig

    def __init__(self, http_client: Optional[SafeHttpClient] = None) -> None:
        self._http = http_client or SafeHttpClient(
            timeout=15.0,
            allowed_private_hosts=["localhost", "127.0.0.1", "ollama", "vllm"],
        )

    def _classify(
        self,
        lg_cfg: LlamaGuardConfig,
        role: str,
        text: str,
    ) -> Optional[Tuple[bool, List[str]]]:
        if not lg_cfg.endpoint_url:
            return None
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if lg_cfg.api_key:
            headers["Authorization"] = f"Bearer {lg_cfg.api_key}"
        payload = {
            "model": lg_cfg.model,
            "messages": [{"role": role, "content": text}],
            "temperature": 0.0,
            "max_tokens": 32,
        }
        try:
            resp = self._http.post_json(lg_cfg.endpoint_url, headers=headers, json_body=payload)
        except Exception:
            if not lg_cfg.fallback_to_native:
                raise
            return None

        raw = ""
        if isinstance(resp, dict):
            choices = resp.get("choices")
            if isinstance(choices, list) and choices:
                msg = choices[0].get("message", {}) if isinstance(choices[0], dict) else {}
                raw = str(msg.get("content") or "")
            elif "response" in resp:
                raw = str(resp["response"])
        return parse_llama_guard_verdict(raw)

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

        lg_cfg = LlamaGuardConfig.model_validate(provider_config or {})
        verdict = self._classify(lg_cfg, "user", sanitized)
        if verdict is None:
            decision.metadata["llama_guard_mode"] = "local_fallback"
            return sanitized, decision

        is_safe, categories = verdict
        decision.metadata["llama_guard_mode"] = "remote_evaluated"
        decision.metadata["llama_guard_model"] = lg_cfg.model
        blocked_hits = [c for c in categories if c in lg_cfg.blocked_categories or c == "UNSPECIFIED"]
        if not is_safe and blocked_hits:
            decision.action = "block"
            decision.violations.extend(f"llama_guard:{cat}" for cat in blocked_hits)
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

        lg_cfg = LlamaGuardConfig.model_validate(provider_config or {})
        verdict = self._classify(lg_cfg, "assistant", cleaned)
        if verdict is None:
            decision.metadata["llama_guard_mode"] = "local_fallback"
            return cleaned, decision

        is_safe, categories = verdict
        decision.metadata["llama_guard_mode"] = "remote_evaluated"
        blocked_hits = [c for c in categories if c in lg_cfg.blocked_categories or c == "UNSPECIFIED"]
        if not is_safe and blocked_hits:
            decision.action = "fallback" if cfg.fallback_on_output_fail else "block"
            decision.violations.extend(f"llama_guard_output:{cat}" for cat in blocked_hits)
        return cleaned, decision

    def status(self, provider_config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        lg_cfg = LlamaGuardConfig.model_validate(provider_config or {})
        return {
            "provider": self.name,
            "model": lg_cfg.model,
            "remote_configured": bool(lg_cfg.endpoint_url),
            "ready": True,
        }
