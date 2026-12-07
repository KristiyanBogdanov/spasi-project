"""Request helpers: build a report once, cache its serialized form, answer with validators."""

from __future__ import annotations

import hashlib
from typing import Any

from fastapi import Request, Response
from pydantic import BaseModel

from ..domain.context import dimensions, resolve_revision
from .errors import invalid
from .reports import BUILDERS, Ctx, P

IMMUTABLE = "public, max-age=31536000, immutable"
REVISION_PATTERN = r"^r-[0-9a-f]{12}$"


def check_revision_param(revision: str | None) -> str | None:
    import re

    if revision is None or revision == "":
        return None
    if not re.match(REVISION_PATTERN, revision):
        raise invalid("revision", "A revision identifier looks like r-0123456789ab.")
    return revision


def cache_key(route: str, revision_id: str, params: P) -> tuple:
    return (revision_id, route, tuple(sorted((k, v) for k, v in params.items() if v not in (None, ""))))


def conditional(
    request: Request, body: bytes, media_type: str, explicit_revision: bool, extra_headers: dict[str, str] | None = None
) -> Response:
    """ETag for every answer; answers for an explicitly requested revision are immutable."""
    etag = '"' + hashlib.sha256(body).hexdigest()[:32] + '"'
    headers = {"ETag": etag, "Cache-Control": IMMUTABLE if explicit_revision else "no-cache", **(extra_headers or {})}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=body, media_type=media_type, headers=headers)


def build_payload(request: Request, name: str, revision: str | None, params: P) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run a builder without caching (used by the CSV export, which needs the structured payload)."""
    state = request.app.state
    with state.engine.connect() as conn:
        rev = resolve_revision(conn, check_revision_param(revision))
        ctx = Ctx(conn, state.settings, rev, dimensions(conn, rev))
        return BUILDERS[name](ctx, params), rev.manifest


def report(
    request: Request, name: str, model: type[BaseModel], revision: str | None, params: P, cacheable: bool = True
) -> Response:
    state = request.app.state
    explicit = check_revision_param(revision) is not None
    with state.engine.connect() as conn:
        rev = resolve_revision(conn, check_revision_param(revision))
        key = cache_key(name, rev.revision_id, params)
        body = state.cache.get(key) if cacheable else None
        if body is None:
            ctx = Ctx(conn, state.settings, rev, dimensions(conn, rev))
            payload = BUILDERS[name](ctx, params)
            body = model.model_validate(payload).model_dump_json().encode("utf-8")
            if cacheable:
                state.cache.put(key, body)
    return conditional(request, body, "application/json", explicit)
