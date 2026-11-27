"""Google Gemini GenerateContent (and Vision) pluggable LLM provider."""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel, Field

from archsynth.plugins.base import LLMProviderPlugin
from archsynth.utils.http import SafeHttpClient


class GeminiLLMConfig(BaseModel):
    """Configuration for Google Gemini API."""

    model: str = Field(default="gemini-2.5-flash", description="Gemini model identifier")
    api_key: Optional[str] = Field(
        default=None, description="Gemini API key (falls back to GEMINI_API_KEY env)"
    )
    base_url: str = Field(
        default="https://generativelanguage.googleapis.com/v1beta",
        description="Gemini REST API base URL",
    )


class GeminiLLMProvider(LLMProviderPlugin):
    """Calls Google Gemini GenerateContent REST API via SafeHttpClient."""

    name = "gemini"
    display_name = "Google Gemini"
    description = "Connects to Google Gemini models with multimodal diagram support."
    config_model = GeminiLLMConfig

    def __init__(self, http_client: Optional[SafeHttpClient] = None) -> None:
        self._http = http_client or SafeHttpClient(timeout=45.0)

    def complete(
        self,
        prompt: str,
        system_prompt: str = "",
        config: Optional[Dict[str, Any]] = None,
        images_base64: Optional[List[Tuple[str, str]]] = None,
    ) -> str:
        parsed = GeminiLLMConfig.model_validate(config or {})
        api_key = parsed.api_key or os.getenv("GEMINI_API_KEY", "")
        if not api_key:
            raise ValueError("Gemini API key is required (set GEMINI_API_KEY or project llm_config.api_key)")

        parts: List[Dict[str, Any]] = [{"text": prompt}]
        for mime_type, b64 in images_base64 or []:
            parts.append({"inline_data": {"mime_type": mime_type, "data": b64}})

        payload: Dict[str, Any] = {"contents": [{"role": "user", "parts": parts}]}
        if system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}

        url = f"{parsed.base_url.rstrip('/')}/models/{parsed.model}:generateContent"
        data = self._http.post_json(
            url,
            headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
            json_body=payload,
        )
        candidates = data.get("candidates", [])
        if not candidates:
            return ""
        text_parts = candidates[0].get("content", {}).get("parts", [])
        return "\n".join(str(part.get("text", "")) for part in text_parts if "text" in part)
