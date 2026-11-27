"""Plug-and-play plugin framework for ArchSynth."""

from __future__ import annotations

from archsynth.plugins.base import (
    BasePlugin,
    LLMProviderPlugin,
    OntologyEvalPlugin,
    OntologyPlugin,
    OutputFormatterPlugin,
    PluginCategory,
    PluginDescriptor,
    SerializerPlugin,
    SourcePlugin,
)
from archsynth.plugins.registry import PluginRegistry, build_default_registry

__all__ = [
    "BasePlugin",
    "LLMProviderPlugin",
    "OntologyEvalPlugin",
    "OntologyPlugin",
    "OutputFormatterPlugin",
    "PluginCategory",
    "PluginDescriptor",
    "PluginRegistry",
    "SerializerPlugin",
    "SourcePlugin",
    "build_default_registry",
]
