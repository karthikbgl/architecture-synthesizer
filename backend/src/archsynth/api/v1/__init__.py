"""API v1 router aggregator."""

from __future__ import annotations

from fastapi import APIRouter

from archsynth.api.v1 import (
    auth,
    chat,
    eval_routes,
    observability,
    ontology,
    plugins,
    projects,
    sources,
    synthesis,
    templates,
)

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(auth.router)
api_v1_router.include_router(plugins.router)
api_v1_router.include_router(projects.router)
api_v1_router.include_router(templates.router)
api_v1_router.include_router(observability.router)
api_v1_router.include_router(sources.router)
api_v1_router.include_router(chat.router)
api_v1_router.include_router(ontology.router)
api_v1_router.include_router(eval_routes.router)
api_v1_router.include_router(synthesis.router)
