"""Plugin catalog discovery and configuration schema validation service."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from archsynth.domain.errors import ValidationError
from archsynth.domain.models import ProjectConfig
from archsynth.plugins.base import PluginCategory, PluginDescriptor
from archsynth.plugins.registry import PluginRegistry


class PluginCatalogService:
    """Exposes registered plugins, JSON Schemas, and centralized config validation."""

    def __init__(self, registry: PluginRegistry) -> None:
        self._registry = registry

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

    def validate_project_config(self, cfg: ProjectConfig) -> ProjectConfig:
        self._registry.get_output(cfg.output_target)
        self._registry.get_serializer(cfg.output_format)
        self.validate_plugin_config(PluginCategory.LLM, cfg.llm_provider, cfg.llm_config)
        self.validate_plugin_config(PluginCategory.ONTOLOGY, cfg.ontology_engine, cfg.ontology_config)
        self.validate_plugin_config(PluginCategory.EVAL, cfg.eval_engine, cfg.eval_config)
        self.validate_plugin_config(PluginCategory.TELEMETRY, cfg.telemetry_provider, cfg.telemetry_config)
        self.validate_plugin_config(PluginCategory.GUARDRAILS, cfg.guardrail_provider, cfg.guardrail_config)
        return cfg
