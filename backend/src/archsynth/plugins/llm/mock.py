"""Deterministic offline Mock LLM provider for reproducible tests and zero-key development."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel, Field

from archsynth.plugins.base import LLMProviderPlugin


class MockLLMConfig(BaseModel):
    """Configuration for deterministic Mock LLM provider."""

    temperature: float = Field(default=0.0, ge=0.0, le=2.0)


class MockLLMProvider(LLMProviderPlugin):
    """Zero-network deterministic LLM provider for local dev, CI, and offline testing."""

    name = "mock"
    display_name = "Mock Provider (Offline)"
    description = "Deterministic offline provider for unit tests and local development without API keys."
    config_model = MockLLMConfig

    def complete(
        self,
        prompt: str,
        system_prompt: str = "",
        config: Optional[Dict[str, Any]] = None,
        images_base64: Optional[List[Tuple[str, str]]] = None,
    ) -> str:
        lower_sys = system_prompt.lower()
        lower_prompt = prompt.lower()

        if "extract" in lower_sys and "json" in lower_sys:
            entities: List[Dict[str, Any]] = []
            if images_base64:
                entities.append(
                    {
                        "name": "Diagram Component",
                        "kind": "container",
                        "description": "Extracted from uploaded architecture diagram image",
                        "technology": "Visual Diagram",
                    }
                )
            if "api" in lower_prompt:
                entities.append(
                    {
                        "name": "API Gateway",
                        "kind": "interface",
                        "description": "Primary API ingress discovered during synthesis",
                        "technology": "HTTPS/REST",
                    }
                )
            return json.dumps({"entities": entities, "relations": [], "business_terms": []})

        if "judge" in lower_sys or "score" in lower_sys:
            return json.dumps({"score": 0.9, "rationale": "Mock judge semantic consistency check"})

        # Grounded Q&A / Dual-arm response behavior:
        # Echoes grounded facts present in prompt so ontology-grounded prompts score higher than raw ones.
        grounded_lines = [
            line.strip()
            for line in prompt.splitlines()
            if any(
                marker in line.lower()
                for marker in ("entity:", "term:", "relation:", "certified", "definition:")
            )
        ]
        if grounded_lines:
            return "Ontology-grounded answer: " + " | ".join(grounded_lines[:10])

        words = re.findall(r"[A-Za-z0-9_-]{3,}", prompt)
        return "Baseline answer: " + " ".join(words[:12])
