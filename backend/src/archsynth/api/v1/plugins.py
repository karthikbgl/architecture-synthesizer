"""Plugin discovery and JSON Schema export endpoints backed by PluginCatalogService."""

from __future__ import annotations

from typing import Dict, List, Optional

from fastapi import APIRouter, Depends

from archsynth.api.deps import get_container
from archsynth.container import AppContainer
from archsynth.plugins.base import PluginCategory, PluginDescriptor

router = APIRouter(prefix="/plugins", tags=["plugins"])


@router.get("", response_model=Dict[str, List[PluginDescriptor]])
def list_plugins(
    category: Optional[PluginCategory] = None,
    container: AppContainer = Depends(get_container),
) -> Dict[str, List[PluginDescriptor]]:
    return container.plugins.list_plugins(category=category)


@router.get("/{category}/{name}", response_model=PluginDescriptor)
def get_plugin_schema(
    category: PluginCategory,
    name: str,
    container: AppContainer = Depends(get_container),
) -> PluginDescriptor:
    return container.plugins.get_descriptor(category, name)
