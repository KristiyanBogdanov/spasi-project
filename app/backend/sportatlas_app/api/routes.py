"""API routes (spec §9)."""
from __future__ import annotations

import json

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from . import queries as q
from .errors import ApiError

router = APIRouter()

CACHE = "public, max-age=300"


def _runtime(request: Request):
    return request.app.state.runtime


def _respond(request: Request, conn, payload, max_age: int = 300) -> Response:
    etag = '"' + q.build_id(conn) + '"'
    headers = {"Cache-Control": f"public, max-age={max_age}", "ETag": etag}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return Response(body, media_type="application/json", headers=headers)


def _with_db(request: Request):
    rt = _runtime(request)
    if not rt.db_ready():
        raise ApiError(503, "not_ready")
    return rt.connection()


@router.get("/status")
def status(request: Request):
    return JSONResponse(_runtime(request).status(), headers={"Cache-Control": "no-store"})


@router.get("/meta")
def meta(request: Request):
    with _with_db(request) as conn:
        return _respond(request, conn, q.meta(conn))
