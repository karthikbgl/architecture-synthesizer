"""Thin FastAPI application factory composing middleware, error handlers, health, and v1 routes."""

from __future__ import annotations

from typing import Dict, Optional

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from archsynth import __version__
from archsynth.api.exceptions import register_exception_handlers
from archsynth.api.middleware import register_middleware
from archsynth.api.v1 import api_v1_router
from archsynth.config import Settings
from archsynth.container import AppContainer, build_container


def create_app(
    settings: Optional[Settings] = None,
    container: Optional[AppContainer] = None,
) -> FastAPI:
    """Create a configured stateless FastAPI application instance."""
    resolved_container = container or build_container(settings=settings)
    cfg = resolved_container.settings

    app = FastAPI(
        title="ArchSynth API",
        version=__version__,
        description=(
            "Ontology-driven, plug-and-play architecture synthesis platform "
            "(C4, Structurizr, CALM, NVIDIA Auto Ontology & Auto Ontology Eval)."
        ),
    )
    app.state.container = resolved_container

    register_middleware(app, cors_origins=cfg.cors_origins)
    register_exception_handlers(app)

    @app.get("/health/live", tags=["health"])
    def liveness() -> Dict[str, str]:
        return resolved_container.health.liveness()

    @app.get("/health/ready", tags=["health"])
    def readiness() -> JSONResponse:
        report = resolved_container.health.readiness()
        status_code = 200 if report["database"] else 503
        return JSONResponse(status_code=status_code, content=report)

    app.include_router(api_v1_router)
    return app


app = create_app()
