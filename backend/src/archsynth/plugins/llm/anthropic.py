"""Anthropic Messages API (and Vision) pluggable LLM provider."""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel, Field

from archsynth.plugins.base import LLMProviderPlugin
from archsynth.utils.http import SafeHttpClient


class AnthropicLLMConfig(BaseModel):
    """Configuration for Anthropic Claude Messages API."""

    model: str = Field(default="claude-3-5-sonnet-latest", description="Anthropic model identifier")
    api_key: Optional[str] = Field(
        default=None, description="Anthropic API key (falls back to ANTHROPIC_API_KEY env)"
    )
    base_url: str = Field(default="https://api.anthropic.com/v1", description="Anthropic API base URL")
    max_tokens: int = Field(default=2048, ge=64, le=8192)


class AnthropicLLMProvider(LLMProviderPlugin):
    """Calls Anthropic Messages API via SafeHttpClient."""

    name = "anthropic"
    display_name = "Anthropic Claude"
    description = "Connects to Anthropic Claude Messages API (supports multimodal diagram vision)."
    config_model = AnthropicLLMConfig

    def __init__(self, http_client: Optional[SafeHttpClient] = None) -> None:
        self._http = http_client or SafeHttpClient(timeout=45.0)

    def complete(
        self,
        prompt: str,
        system_prompt: str = "",
        config: Optional[Dict[str, Any]] = None,
        images_base64: Optional[List[Tuple[str, str]]] = None,
    ) -> str:
        parsed = AnthropicLLMConfig.model_validate(config or {})
        api_key = parsed.api_key or os.getenv("ANTHROPIC_API_KEY", "")
        if not api_key:
            raise ValueError(
                "Anthropic API key is required (set ANTHROPIC_API_KEY or project llm_config.api_key)"
            )

        content_blocks: List[Dict[str, Any]] = [{"type": "text", "text": prompt}]
        for mime_type, b64 in images_base64 or []:
            content_blocks.append(
                {
                    "type": "image",
                    "source": {"type": "base64", "media_type": mime_type, "data": b64},
                }
            )
        payload: Dict[str, Any] = {
            "model": parsed.model,
            "max_tokens": parsed.max_tokens,
            "messages": [{"role": "user", "content": content_blocks}],
        }
        if system_prompt:
            payload["system"] = system_prompt

        url = f"{parsed.base_url.rstrip('/')}/messages"
        data = self._http.post_json(
            url,
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
            json_body=payload,
        )
        blocks = data.get("content", [])
        return "\n".join(str(b.get("text", "")) for b in blocks if b.get("type") == "text")
