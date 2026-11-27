"""Centralized domain & security exception handlers for FastAPI."""

from __future__ import annotations

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from archsynth.domain.errors import ArchSynthError
from archsynth.utils.files import PathSecurityError
from archsynth.utils.http import SSRFBlockedError


def register_exception_handlers(app: FastAPI) -> None:
    """Map typed domain, security, and upstream connector exceptions to clean HTTP JSON responses."""

    @app.exception_handler(ArchSynthError)
    async def handle_domain_error(_request: Request, exc: ArchSynthError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

    @app.exception_handler(SSRFBlockedError)
    async def handle_ssrf_error(_request: Request, exc: SSRFBlockedError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.exception_handler(PathSecurityError)
    async def handle_path_error(_request: Request, exc: PathSecurityError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.exception_handler(httpx.HTTPStatusError)
    async def handle_upstream_status_error(_request: Request, exc: httpx.HTTPStatusError) -> JSONResponse:
        code = exc.response.status_code
        remaining = exc.response.headers.get("x-ratelimit-remaining", "")
        body_lower = exc.response.text.lower()
        if code == 429 or (code == 403 and (remaining == "0" or "rate limit" in body_lower)):
            detail = (
                f"Upstream API rate limit exceeded (HTTP {code}) for {exc.request.url}. "
                "Add a Personal Access Token in the source configuration or retry after the limit resets."
            )
        else:
            detail = (
                f"Upstream connector request failed with HTTP {code} for {exc.request.url}. "
                "Verify repository/wiki coordinates, branch name, or access token."
            )
        return JSONResponse(status_code=502, content={"detail": detail})

    @app.exception_handler(httpx.HTTPError)
    async def handle_upstream_transport_error(_request: Request, exc: httpx.HTTPError) -> JSONResponse:
        return JSONResponse(
            status_code=502,
            content={"detail": f"Upstream connector network error: {exc}"},
        )
