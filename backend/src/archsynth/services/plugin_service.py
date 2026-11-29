"""Plugin catalog discovery, runtime mode enforcement, and config schema validation service."""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

from archsynth.domain.errors import ValidationError
from archsynth.domain.models import ProjectConfig, SystemRuntimeSettings
from archsynth.plugins.base import PluginCategory, PluginDescriptor
from archsynth.plugins.registry import PluginRegistry

_LLM_ENV_KEY_MAP: Dict[str, str] = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "google": "GOOGLE_API_KEY",
    "nvidia": "NVIDIA_API_KEY",
    "azure_openai": "AZURE_OPENAI_API_KEY",
}


class PluginCatalogService:
    """Exposes registered plugins, JSON Schemas, runtime settings, and centralized config validation."""

    def __init__(
        self,
        registry: PluginRegistry,
        system_settings: Optional[SystemRuntimeSettings] = None,
    ) -> None:
        self._registry = registry
        self._system_settings = system_settings or SystemRuntimeSettings()
        self._ontology_override_active = False

    def get_system_settings(self) -> SystemRuntimeSettings:
        return self._system_settings.model_copy(deep=True)

    def update_system_settings(self, next_settings: SystemRuntimeSettings) -> SystemRuntimeSettings:
        self._system_settings = next_settings.model_copy(deep=True)
        self._ontology_override_active = True
        return self.get_system_settings()

    @property
    def ontology_override_active(self) -> bool:
        return self._ontology_override_active

    def list_plugins(self, category: Optional[PluginCategory] = None) -> Dict[str, List[PluginDescriptor]]:
        return self._registry.list_descriptors(category=category)

    def get_descriptor(self, category: PluginCategory, name: str) -> PluginDescriptor:
        return self._registry.get(category, name).describe()

    def validate_plugin_config(
        self, category: PluginCategory, name: str, config: Dict[str, Any]
    ) -> Dict[str, Any]:
        plugin = self._registry.get(category, name)
        try:
            return plugin.validate_config(config).model_dump()
        except Exception as exc:
            raise ValidationError(f"Invalid config for {category.value} plugin {name!r}: {exc}") from exc

    def test_llm_connection(self, provider_name: str, llm_config: Dict[str, Any]) -> Dict[str, Any]:
        """Verify API key presence (when local_mode is off) and live LLM reachability."""
        self.validate_plugin_config(PluginCategory.LLM, provider_name, llm_config)
        if not self._system_settings.local_mode and provider_name == "mock":
            raise ValidationError(
                "Local mode is disabled. Select a live LLM provider with a valid API key "
                "(static code/doc parsing remains available)."
            )
        if provider_name not in {"mock", "ollama"}:
            env_var = _LLM_ENV_KEY_MAP.get(provider_name, "")
            has_key = bool(str(llm_config.get("api_key") or "").strip()) or bool(
                env_var and os.environ.get(env_var, "").strip()
            )
            if not self._system_settings.local_mode and not has_key:
                raise ValidationError(
                    f"API key is required for LLM provider '{provider_name}' when Local Mode is off. "
                    "Static parsing still works without an LLM."
                )
        if provider_name == "mock":
            return {"ok": True, "provider": provider_name, "message": "Mock LLM ready (Local Mode)."}
        if not self._system_settings.require_llm_connectivity_check:
            return {"ok": True, "provider": provider_name, "message": "API key validated."}
        llm = self._registry.get_llm(provider_name)
        try:
            reply = llm.complete(
                prompt="Reply with OK.",
                system_prompt="Connectivity check.",
                config=llm_config,
            )
        except Exception as exc:
            raise ValidationError(
                f"Unable to connect to LLM provider '{provider_name}': {exc}. "
                "Configuration was not saved — static parsing still works without an LLM."
            ) from exc
        if not str(reply or "").strip():
            raise ValidationError(
                f"LLM provider '{provider_name}' returned an empty response during connectivity check."
            )
        return {"ok": True, "provider": provider_name, "message": f"Connected to {provider_name}."}

    def validate_project_config(self, cfg: ProjectConfig) -> ProjectConfig:
        self._registry.get_output(cfg.output_target)
        self._registry.get_serializer(cfg.output_format)
        self.validate_plugin_config(PluginCategory.LLM, cfg.llm_provider, cfg.llm_config)
        self.validate_plugin_config(PluginCategory.ONTOLOGY, cfg.ontology_engine, cfg.ontology_config)
        self.validate_plugin_config(PluginCategory.EVAL, cfg.eval_engine, cfg.eval_config)
        self.validate_plugin_config(PluginCategory.TELEMETRY, cfg.telemetry_provider, cfg.telemetry_config)
        self.validate_plugin_config(PluginCategory.GUARDRAILS, cfg.guardrail_provider, cfg.guardrail_config)
        if not self._system_settings.local_mode:
            self.test_llm_connection(cfg.llm_provider, cfg.llm_config)
        return cfg
