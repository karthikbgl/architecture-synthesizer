"""Dynamic Plugin Registry supporting built-in and third-party entry_points plugins."""

from __future__ import annotations

import importlib.metadata
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, TypeVar, cast

from archsynth.domain.errors import PluginError
from archsynth.plugins.base import (
    ArtifactStoragePlugin,
    BasePlugin,
    GuardrailProviderPlugin,
    IdentityProviderPlugin,
    LLMProviderPlugin,
    OntologyEvalPlugin,
    OntologyPlugin,
    OutputFormatterPlugin,
    PluginCategory,
    PluginDescriptor,
    SerializerPlugin,
    SkillPlugin,
    SourcePlugin,
    TelemetryPlugin,
    WorkflowTemplatePlugin,
)

TPlugin = TypeVar("TPlugin", bound=BasePlugin)

ENTRY_POINT_GROUPS: Dict[PluginCategory, str] = {
    PluginCategory.SOURCES: "archsynth.sources",
    PluginCategory.ONTOLOGY: "archsynth.ontology",
    PluginCategory.EVAL: "archsynth.eval",
    PluginCategory.LLM: "archsynth.llm",
    PluginCategory.OUTPUTS: "archsynth.outputs",
    PluginCategory.SERIALIZERS: "archsynth.serializers",
    PluginCategory.WORKFLOWS: "archsynth.workflows",
    PluginCategory.TELEMETRY: "archsynth.telemetry",
    PluginCategory.STORAGE: "archsynth.storage",
    PluginCategory.SKILLS: "archsynth.skills",
    PluginCategory.GUARDRAILS: "archsynth.guardrails",
    PluginCategory.IDENTITY: "archsynth.identity",
}


class PluginRegistry:
    """Central registry for plug-and-play ArchSynth modules."""

    def __init__(self) -> None:
        self._store: Dict[PluginCategory, Dict[str, BasePlugin]] = {
            category: {} for category in PluginCategory
        }

    def register(self, plugin: BasePlugin) -> None:
        """Register a plugin instance under its declared category and name."""
        self._store[plugin.category][plugin.name] = plugin

    def get(self, category: PluginCategory, name: str) -> BasePlugin:
        """Retrieve a plugin by category and name or raise PluginError."""
        plugins = self._store[category]
        if name not in plugins:
            available = ", ".join(sorted(plugins.keys())) or "none"
            raise PluginError(f"Unknown {category.value} plugin {name!r}. Available: {available}")
        return plugins[name]

    def get_source(self, name: str) -> SourcePlugin:
        return cast(SourcePlugin, self.get(PluginCategory.SOURCES, name))

    def get_ontology(self, name: str) -> OntologyPlugin:
        return cast(OntologyPlugin, self.get(PluginCategory.ONTOLOGY, name))

    def get_eval(self, name: str) -> OntologyEvalPlugin:
        return cast(OntologyEvalPlugin, self.get(PluginCategory.EVAL, name))

    def get_llm(self, name: str) -> LLMProviderPlugin:
        return cast(LLMProviderPlugin, self.get(PluginCategory.LLM, name))

    def get_output(self, name: str) -> OutputFormatterPlugin:
        return cast(OutputFormatterPlugin, self.get(PluginCategory.OUTPUTS, name))

    def get_serializer(self, name: str) -> SerializerPlugin:
        return cast(SerializerPlugin, self.get(PluginCategory.SERIALIZERS, name))

    def get_workflow(self, name: str) -> WorkflowTemplatePlugin:
        return cast(WorkflowTemplatePlugin, self.get(PluginCategory.WORKFLOWS, name))

    def get_telemetry(self, name: str) -> TelemetryPlugin:
        return cast(TelemetryPlugin, self.get(PluginCategory.TELEMETRY, name))

    def get_storage(self, name: str) -> ArtifactStoragePlugin:
        return cast(ArtifactStoragePlugin, self.get(PluginCategory.STORAGE, name))

    def get_guardrail(self, name: str) -> GuardrailProviderPlugin:
        return cast(GuardrailProviderPlugin, self.get(PluginCategory.GUARDRAILS, name))

    def list_guardrails(self) -> List[GuardrailProviderPlugin]:
        """Return all registered guardrail adapters ordered by name."""
        adapters = [cast(GuardrailProviderPlugin, p) for p in self._store[PluginCategory.GUARDRAILS].values()]
        return sorted(adapters, key=lambda g: g.name)

    def get_identity(self, name: str) -> IdentityProviderPlugin:
        return cast(IdentityProviderPlugin, self.get(PluginCategory.IDENTITY, name))

    def list_identities(self) -> List[IdentityProviderPlugin]:
        """Return all registered RBAC identity/directory adapters ordered by name."""
        adapters = [cast(IdentityProviderPlugin, p) for p in self._store[PluginCategory.IDENTITY].values()]
        return sorted(adapters, key=lambda i: i.name)

    def list_skills(self) -> List[SkillPlugin]:
        """Return all registered skill packs ordered by descending priority."""
        skills = [cast(SkillPlugin, p) for p in self._store[PluginCategory.SKILLS].values()]
        return sorted(skills, key=lambda s: (-s.spec.priority, s.name))

    def list_descriptors(self, category: PluginCategory | None = None) -> Dict[str, List[PluginDescriptor]]:
        """Export plugin metadata and JSON Schemas grouped by category."""
        categories = [category] if category is not None else list(PluginCategory)
        result: Dict[str, List[PluginDescriptor]] = {}
        for cat in categories:
            result[cat.value] = [plugin.describe() for _, plugin in sorted(self._store[cat].items())]
        return result

    def load_entry_points(self) -> int:
        """Discover and register third-party plugins advertised via Python entry_points."""
        loaded = 0
        all_eps: Any = importlib.metadata.entry_points()
        for category, group in ENTRY_POINT_GROUPS.items():
            if hasattr(all_eps, "select"):
                group_eps = list(all_eps.select(group=group))
            else:
                group_eps = list(all_eps.get(group, []))
            for ep in group_eps:
                if ep.name in self._store[category]:
                    continue
                plugin_cls = ep.load()
                plugin_instance = plugin_cls()
                self.register(plugin_instance)
                loaded += 1
        return loaded


def build_default_registry(
    load_external_entry_points: bool = True,
    custom_skill_dirs: Optional[Sequence[Path]] = None,
) -> PluginRegistry:
    """Instantiate registry with all built-in plugins plus optional third-party entry points."""
    from archsynth.plugins.eval.native_eval import NativeOntologyEvalPlugin
    from archsynth.plugins.eval.nvidia_auto_ontology_eval import NvidiaAutoOntologyEvalPlugin
    from archsynth.plugins.guardrails.llama_guard import LlamaGuardAdapter
    from archsynth.plugins.guardrails.native import NativeGuardrailsAdapter
    from archsynth.plugins.guardrails.nemo import NemoGuardrailsAdapter
    from archsynth.plugins.identity.ldap import LdapDirectoryAdapter
    from archsynth.plugins.identity.local import LocalDirectoryAdapter
    from archsynth.plugins.identity.oidc import OidcDirectoryAdapter
    from archsynth.plugins.llm.anthropic import AnthropicLLMProvider
    from archsynth.plugins.llm.gemini import GeminiLLMProvider
    from archsynth.plugins.llm.mock import MockLLMProvider
    from archsynth.plugins.llm.ollama import OllamaLLMProvider
    from archsynth.plugins.llm.openai import OpenAILLMProvider
    from archsynth.plugins.ontology.native_graph import NativeGraphOntologyPlugin
    from archsynth.plugins.ontology.nvidia_auto_ontology import NvidiaAutoOntologyPlugin
    from archsynth.plugins.outputs.c4 import C4OutputPlugin
    from archsynth.plugins.outputs.calm import CalmOutputPlugin
    from archsynth.plugins.outputs.ontology_graph import OntologyGraphOutputPlugin
    from archsynth.plugins.outputs.structurizr import StructurizrOutputPlugin
    from archsynth.plugins.serializers.formats import (
        JsonSerializerPlugin,
        MarkdownSerializerPlugin,
        YamlSerializerPlugin,
    )
    from archsynth.plugins.sources.confluence import ConfluenceSourcePlugin
    from archsynth.plugins.sources.conversational import ConversationalSourcePlugin
    from archsynth.plugins.sources.diagram import DiagramSourcePlugin
    from archsynth.plugins.sources.document import DocumentSourcePlugin
    from archsynth.plugins.sources.github import GitHubSourcePlugin
    from archsynth.plugins.sources.gitlab import GitLabSourcePlugin
    from archsynth.plugins.sources.local_folder import LocalFolderSourcePlugin
    from archsynth.plugins.storage.artifact_backends import (
        ConfluenceArtifactStoragePlugin,
        LocalArtifactStoragePlugin,
        S3ArtifactStoragePlugin,
        SharePointArtifactStoragePlugin,
    )
    from archsynth.plugins.telemetry.langfuse_plugin import LangfuseTelemetryPlugin
    from archsynth.plugins.telemetry.local_plugin import LocalTelemetryPlugin
    from archsynth.plugins.workflows.langchain_engine import LangChainWorkflowPlugin
    from archsynth.plugins.workflows.langgraph_engine import LangGraphWorkflowPlugin
    from archsynth.skills.loader import discover_skill_plugins

    registry = PluginRegistry()
    skill_plugins = discover_skill_plugins(
        custom_skill_dirs if custom_skill_dirs is not None else [Path(".archsynth/skills")]
    )
    built_ins: List[BasePlugin] = [
        # Sources
        ConversationalSourcePlugin(),
        LocalFolderSourcePlugin(),
        GitHubSourcePlugin(),
        GitLabSourcePlugin(),
        ConfluenceSourcePlugin(),
        DocumentSourcePlugin(),
        DiagramSourcePlugin(),
        # Ontology Engines
        NativeGraphOntologyPlugin(skills=skill_plugins),
        NvidiaAutoOntologyPlugin(skills=skill_plugins),
        # Ontology Evaluators
        NativeOntologyEvalPlugin(),
        NvidiaAutoOntologyEvalPlugin(),
        # LLM Providers
        MockLLMProvider(),
        OpenAILLMProvider(),
        AnthropicLLMProvider(),
        GeminiLLMProvider(),
        OllamaLLMProvider(),
        # Output Formatters
        C4OutputPlugin(),
        StructurizrOutputPlugin(),
        CalmOutputPlugin(),
        OntologyGraphOutputPlugin(),
        # Serializers
        JsonSerializerPlugin(),
        YamlSerializerPlugin(),
        MarkdownSerializerPlugin(),
        # Workflow Template Engines (LangGraph & LangChain)
        LangGraphWorkflowPlugin(),
        LangChainWorkflowPlugin(),
        # Telemetry / Observability Sinks (Langfuse & Local)
        LangfuseTelemetryPlugin(),
        LocalTelemetryPlugin(),
        # Decoupled Artifact Storage Backends (Local default, Confluence, SharePoint, S3)
        LocalArtifactStoragePlugin(),
        ConfluenceArtifactStoragePlugin(),
        SharePointArtifactStoragePlugin(),
        S3ArtifactStoragePlugin(),
        # Pluggable 4-Gate Guardrails Adapters (Native, NVIDIA NeMo, Meta Llama Guard, BYO)
        NativeGuardrailsAdapter(),
        NemoGuardrailsAdapter(),
        LlamaGuardAdapter(),
        # Pluggable RBAC Identity / Directory Adapters (Local, LDAP/AD, OIDC/Entra/Okta, BYO)
        LocalDirectoryAdapter(),
        LdapDirectoryAdapter(),
        OidcDirectoryAdapter(),
        # Declarative Skill Packs (Tech Stack, Domain/DDD, Adapters, System Design Patterns)
        *skill_plugins,
    ]
    for plugin in built_ins:
        registry.register(plugin)
    if load_external_entry_points:
        registry.load_entry_points()
    return registry
