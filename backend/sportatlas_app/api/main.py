"""FastAPI application: read-only, versioned under /api/v1, same origin as the UI."""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy import Engine
from starlette.exceptions import HTTPException as StarletteHTTPException

from .. import __version__
from ..config import Settings, load_settings
from ..db.engine import api_engine
from .cache import ResponseCache
from .docs_page import render_docs
from .errors import ApiError
from .ratelimit import RateLimiter, TrustedProxies
from .routers import analytics, catalog, export, meta

LOG = logging.getLogger("sportatlas.api")
PREFIX = "/api/v1"
DESCRIPTION = """
Public, read-only API of **SportAtlas BG** - an unofficial analytical view of the open data of the register of
sports clubs (Ministry of Youth and Sports, data.egov.bg). It is not an official register.

* Only `GET`. No authentication, no write routes, no query language.
* Every answer names the `dataset_revision`, the version(s) of the register, the applied filters, the unit and the
  methodology version. Numbers are raw; rounding is done by clients.
* `null` means unknown, not comparable or not applicable (see `status`). `0` is a measured zero.
* Lists are given as comma-separated identifiers. A geographic value always means the registered seat of a club,
  never the place of training.
* Indicators are counts of registrations, of distinct legal entities, of sport categories and of territories from
  the register itself; nothing else is offered.
"""


def create_app(settings: Settings | None = None, engine: Engine | None = None) -> FastAPI:
    settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        if engine is None:
            app.state.engine.dispose()

    app = FastAPI(
        title="SportAtlas BG API",
        version=__version__,
        description=DESCRIPTION,
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
        debug=False,
    )
    app.state.settings = settings
    app.state.engine = engine or api_engine(settings)
    app.state.cache = ResponseCache()
    app.state.limiter = RateLimiter(settings.rate_limit_per_minute)
    app.state.export_limiter = RateLimiter(settings.rate_limit_export_per_minute)
    app.state.proxies = TrustedProxies(settings.trusted_proxy_hosts)
    logging.basicConfig(level=getattr(logging, settings.log_level), format="%(message)s", force=True)

    def error_response(
        status: int, code: str, message: str, details: dict[str, Any] | None = None, headers: dict[str, str] | None = None
    ) -> JSONResponse:
        body: dict[str, Any] = {"code": code, "message": message}
        if details is not None:
            body["details"] = details
        return JSONResponse(body, status_code=status, headers={"Cache-Control": "no-store", **(headers or {})})

    @app.exception_handler(ApiError)
    async def on_api_error(_request: Request, exc: ApiError) -> JSONResponse:
        return error_response(exc.status, exc.code, exc.message, exc.details, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def on_validation(_request: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        param = str((first.get("loc") or ["", ""])[-1])
        return error_response(
            422,
            "invalid_parameter",
            "A request parameter is missing or invalid.",
            {"parameter": param, "reason": str(first.get("type", ""))},
        )

    @app.exception_handler(StarletteHTTPException)
    async def on_http(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        if exc.status_code == 404:
            return error_response(404, "not_found", "There is no such route.")
        if exc.status_code == 405:
            return error_response(405, "not_found", "Only GET is supported.")
        return error_response(exc.status_code, "internal_error", "The request could not be served.")

    @app.exception_handler(Exception)
    async def on_unexpected(_request: Request, exc: Exception) -> JSONResponse:
        LOG.error("unhandled %s", type(exc).__name__)  # the type only: no message, no values, no stack trace to the client
        return error_response(500, "internal_error", "An internal error occurred.")

    @app.middleware("http")
    async def guard(request: Request, call_next):
        started = time.monotonic()
        path = request.url.path
        response = None
        if path.startswith(PREFIX) and not path.endswith(("/healthz", "/readyz")):
            client = app.state.proxies.client_of(
                request.client.host if request.client else None, request.headers.get("x-forwarded-for")
            )
            limiter = app.state.export_limiter if path.startswith(PREFIX + "/export/") else app.state.limiter
            allowed, retry = limiter.check(client)
            if not allowed:
                response = error_response(
                    429,
                    "rate_limited",
                    "Too many requests; try again later.",
                    {"retry_after_s": retry},
                    {"Retry-After": str(retry)},
                )
        if response is None:
            try:
                response = await call_next(request)
            except Exception as exc:  # noqa: BLE001 - last line of defence: never a stack trace in a response
                LOG.error("unhandled %s", type(exc).__name__)
                response = error_response(500, "internal_error", "An internal error occurred.")
        response.headers["X-Content-Type-Options"] = "nosniff"
        route = request.scope.get("route")
        template = getattr(route, "path", None) or "unmatched"
        # method, route TEMPLATE, status, duration - never the query string (it may hold a search text) and never the IP
        LOG.info("%s %s %s %.1fms", request.method, template, response.status_code, (time.monotonic() - started) * 1000)
        return response

    app.add_middleware(GZipMiddleware, minimum_size=1024)
    if settings.cors_dev_origin:
        from fastapi.middleware.cors import CORSMiddleware

        app.add_middleware(CORSMiddleware, allow_origins=[settings.cors_dev_origin], allow_methods=["GET"], allow_headers=["*"])

    @app.get("/api/docs", include_in_schema=False)
    def docs() -> HTMLResponse:
        """Plain HTML reference without scripts or third-party assets."""
        return HTMLResponse(render_docs(app.openapi()), headers={"Cache-Control": "no-cache"})

    for router in (meta.router, analytics.router, catalog.router, export.router):
        app.include_router(router, prefix=PREFIX)
    return app


_APP: FastAPI | None = None


def __getattr__(name: str) -> FastAPI:
    """``uvicorn sportatlas_app.api.main:app`` - the app is created lazily so imports never need a database."""
    global _APP
    if name == "app":
        if _APP is None:
            _APP = create_app()
        return _APP
    raise AttributeError(name)
