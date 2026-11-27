"""Local Ollama LLM provider for air-gapped / on-premise synthesis."""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel, Field

from archsynth.plugins.base import LLMProviderPlugin
from archsynth.utils.http import SafeHttpClient


class OllamaLLMConfig(BaseModel):
    """Configuration for local Ollama server."""

    model: str = Field(default="llama3.2", description="Ollama model name")
    base_url: str = Field(
        default_factory=lambda: os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
        description="Ollama server URL",
    )


class OllamaLLMProvider(LLMProviderPlugin):
    """Calls local Ollama /api/chat endpoint."""

    name = "ollama"
    display_name = "Ollama (Local)"
    description = "Runs air-gapped local inference via Ollama."
    config_model = OllamaLLMConfig

    def __init__(self, http_client: Optional[SafeHttpClient] = None) -> None:
        self._http = http_client or SafeHttpClient(
            timeout=60.0,
            allowed_private_hosts=["localhost", "127.0.0.1", "ollama"],
        )

    def complete(
        self,
        prompt: str,
        system_prompt: str = "",
        config: Optional[Dict[str, Any]] = None,
        images_base64: Optional[List[Tuple[str, str]]] = None,
    ) -> str:
        parsed = OllamaLLMConfig.model_validate(config or {})
        messages: List[Dict[str, Any]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        user_msg: Dict[str, Any] = {"role": "user", "content": prompt}
        if images_base64:
            user_msg["images"] = [b64 for _, b64 in images_base64]
        messages.append(user_msg)

        url = f"{parsed.base_url.rstrip('/')}/api/chat"
        data = self._http.post_json(
            url,
            json_body={"model": parsed.model, "messages": messages, "stream": False},
        )
        return str(data.get("message", {}).get("content", ""))
