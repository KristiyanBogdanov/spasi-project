"""API routes (spec §9)."""
from __future__ import annotations

import json
import re

from fastapi import APIRouter, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from ..etl.names import transliterate
from . import queries as q
from .csvout import csv_bytes
from .errors import ApiError

router = APIRouter()

CACHE = "public, max-age=300"


def _runtime(request: Request):
    return request.app.state.runtime


def _respond(request: Request, conn, payload, max_age: int = 300, tag: str | None = None) -> Response:
    etag = '"' + (tag or q.build_id(conn)) + '"'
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
        payload = q.meta(conn)
        # the footer's „Последна проверка“ changes without a new build: it is part of this ETag (FIX_SPEC_1 B3)
        checked = payload["sources"].get("last_checked_at") or ""
        return _respond(request, conn, payload, tag=q.build_id(conn) + "-" + checked.replace(":", "").replace("-", ""))


def _limit(limit: int) -> int:
    if limit < 1 or limit > 500:
        raise ApiError(400, "bad_limit")
    return limit


@router.get("/geo/{name}")
def geo(request: Request, name: str):
    if name not in ("municipalities", "districts"):
        raise ApiError(404, "not_found")
    path = _runtime(request).settings.geo_dir / f"{name}.geojson"
    if not path.exists():
        raise ApiError(503, "not_ready")
    return FileResponse(path, media_type="application/geo+json", headers={"Cache-Control": "public, max-age=86400"})


@router.get("/overview")
def overview(request: Request, v: str | None = None, b: str | None = None):
    with _with_db(request) as conn:
        return _respond(request, conn, q.overview(conn, v, b))


@router.get("/map")
def map_(request: Request, v: str | None = None, b: str | None = None, level: str = "m", sport: str | None = None):
    with _with_db(request) as conn:
        return _respond(request, conn, q.map_units(conn, v, b, level, sport or None))


@router.get("/places/{code}")
def place(request: Request, code: str, v: str | None = None, b: str | None = None):
    with _with_db(request) as conn:
        return _respond(request, conn, q.place(conn, code, v, b))


@router.get("/places/{code}/clubs")
def place_clubs(request: Request, code: str, v: str | None = None, sport: str | None = None, q_: str | None = Query(None, alias="q"),
                offset: int = 0, limit: int = 50):
    with _with_db(request) as conn:
        return _respond(request, conn, q.clubs(conn, v, place_code=code, sport=sport or None, q=q_, offset=max(0, offset),
                                               limit=_limit(limit)))


@router.get("/sports")
def sports(request: Request, v: str | None = None, b: str | None = None, kind: str = "sports"):
    with _with_db(request) as conn:
        return _respond(request, conn, q.sports_list(conn, v, b, kind))


@router.get("/sports/heatmap")
def heatmap(request: Request, v: str | None = None):
    with _with_db(request) as conn:
        return _respond(request, conn, q.heatmap(conn, v))


@router.get("/sports/{slug}")
def sport(request: Request, slug: str, v: str | None = None, b: str | None = None):
    with _with_db(request) as conn:
        return _respond(request, conn, q.sport(conn, slug, v, b))


@router.get("/sports/{slug}/clubs")
def sport_clubs(request: Request, slug: str, v: str | None = None, district: str | None = None, offset: int = 0, limit: int = 50):
    with _with_db(request) as conn:
        return _respond(request, conn, q.clubs(conn, v, sport=slug, district=district or None, offset=max(0, offset),
                                               limit=_limit(limit)))


@router.get("/trends")
def trends(request: Request, v: str | None = None, b: str | None = None):
    with _with_db(request) as conn:
        return _respond(request, conn, q.trends(conn, v, b))


@router.get("/deletions")
def deletions(request: Request, v: str | None = None, by: str = "sport"):
    with _with_db(request) as conn:
        return _respond(request, conn, q.deletions(conn, v, by))


def _file_part(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", transliterate(text)).strip("-")


@router.get("/clubs.csv")
def clubs_csv(request: Request, v: str | None = None, place: str | None = None, sport: str | None = None,
              q_: str | None = Query(None, alias="q"), district: str | None = None):
    if not place and not sport:
        raise ApiError(400, "place_or_sport_required")
    with _with_db(request) as conn:
        data = q.clubs(conn, v, place_code=place or None, sport=sport or None, q=q_, district=district or None, paged=False)
        month = lambda it: (it["registration_date"] or "")[:7]  # noqa: E731 - ISO year-month
        if place:
            kind, prow = q.place_kind(conn, place)
            if kind == "municipality":
                header = ["клуб", "спорт", "федерация", "населено място", "вписан"]
                rows = [[it["name"], it["sport"], it["federation"], it["settlement"], month(it)] for it in data["items"]]
            else:
                header = ["клуб", "спорт", "федерация", "община", "вписан"]
                rows = [[it["name"], it["sport"], it["federation"], it["municipality"], month(it)] for it in data["items"]]
            parts = [_file_part(prow["name"])] + ([sport] if sport else [])
        else:
            header = ["клуб", "община", "вписан"]
            rows = [[it["name"], it["municipality"], month(it)] for it in data["items"]]
            parts = [sport]
            if district:
                parts.append(_file_part(q.place_kind(conn, district)[1]["name"]))
        name = "sportatlas_klubove_" + "_".join(parts) + "_" + data["v"] + ".csv"
        etag = '"' + q.build_id(conn) + '"'
    return Response(csv_bytes(header, rows), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": CACHE, "ETag": etag})
