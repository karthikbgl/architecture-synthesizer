"""OpenAI Chat Completions (and Vision) pluggable LLM provider."""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel, Field

from archsynth.plugins.base import LLMProviderPlugin
from archsynth.utils.http import SafeHttpClient


class OpenAILLMConfig(BaseModel):
    """Configuration for OpenAI-compatible inference endpoints."""

    model: str = Field(default="gpt-4o-mini", description="OpenAI model identifier")
    api_key: Optional[str] = Field(
        default=None, description="OpenAI API key (falls back to OPENAI_API_KEY env)"
    )
    base_url: str = Field(default="https://api.openai.com/v1", description="OpenAI-compatible base URL")
    temperature: float = Field(default=0.1, ge=0.0, le=2.0)


class OpenAILLMProvider(LLMProviderPlugin):
    """Calls OpenAI (or OpenAI-compatible) Chat Completions API via SafeHttpClient."""

    name = "openai"
    display_name = "OpenAI"
    description = "Connects to OpenAI or OpenAI-compatible endpoints (supports multimodal vision)."
    config_model = OpenAILLMConfig

    def __init__(self, http_client: Optional[SafeHttpClient] = None) -> None:
        self._http = http_client or SafeHttpClient(timeout=45.0)

    def complete(
        self,
        prompt: str,
        system_prompt: str = "",
        config: Optional[Dict[str, Any]] = None,
        images_base64: Optional[List[Tuple[str, str]]] = None,
    ) -> str:
        parsed = OpenAILLMConfig.model_validate(config or {})
        api_key = parsed.api_key or os.getenv("OPENAI_API_KEY", "")
        if not api_key:
            raise ValueError("OpenAI API key is required (set OPENAI_API_KEY or project llm_config.api_key)")

        messages: List[Dict[str, Any]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})

        if images_base64:
            content_parts: List[Dict[str, Any]] = [{"type": "text", "text": prompt}]
            for mime_type, b64 in images_base64:
                content_parts.append(
                    {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64}"}}
                )
            messages.append({"role": "user", "content": content_parts})
        else:
            messages.append({"role": "user", "content": prompt})

        url = f"{parsed.base_url.rstrip('/')}/chat/completions"
        data = self._http.post_json(
            url,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json_body={"model": parsed.model, "temperature": parsed.temperature, "messages": messages},
        )
        return str(data["choices"][0]["message"]["content"])
