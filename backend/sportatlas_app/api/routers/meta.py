"""Health, capabilities, status, provenance, versions, dimensions and geometry."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Path, Query, Request, Response
from sqlalchemy import text

from ... import __version__
from ...domain import snapshots as snap_q
from ...domain.clubs import catalog_available
from ...domain.context import resolve_revision
from ...methodology import methodology_version
from .. import schemas as s
from ..deps import check_revision_param, conditional, report
from ..errors import ApiError, invalid
from ..reports import base_warnings, source_of, warn

router = APIRouter()
Revision = Annotated[str | None, Query(description="Revision identifier (r-…); omitted = the current revision")]
SnapshotQ = Annotated[str | None, Query(description="Label of a main-register version; omitted = the newest")]
ERRORS: dict[int | str, dict[str, Any]] = {
    404: {"model": s.ErrorBody},
    410: {"model": s.ErrorBody},
    422: {"model": s.ErrorBody},
    429: {"model": s.ErrorBody},
    503: {"model": s.ErrorBody},
}


@router.get("/healthz", tags=["service"], summary="The process is alive")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get(
    "/readyz",
    tags=["service"],
    summary="The database is reachable and a revision is published",
    responses={503: {"model": s.ErrorBody}},
)
def readyz(request: Request) -> dict[str, str]:
    try:
        with request.app.state.engine.connect() as conn:
            current = conn.execute(text("SELECT revision_id FROM core.revision WHERE is_current")).scalar()
    except Exception as exc:  # noqa: BLE001
        raise ApiError(503, "no_published_data", "The database is not reachable.") from exc
    if current is None:
        raise ApiError(503, "no_published_data", "No data has been published yet.")
    return {"status": "ready", "current_revision": current}


@router.get(
    "/capabilities",
    tags=["service"],
    response_model=s.Capabilities,
    summary="What is enabled in this installation (the UI learns it only from here)",
)
def capabilities(request: Request) -> s.Capabilities:
    settings = request.app.state.settings
    with request.app.state.engine.connect() as conn:
        cur = (
            conn.execute(
                text("SELECT revision_id, data_mode, published_at, latest_active_label FROM core.revision WHERE is_current")
            )
            .mappings()
            .first()
        )
        boot = snap_q.app_state(conn).get("bootstrap") or {}
        catalog = catalog_available(conn, settings.catalog_enabled, cur["revision_id"] if cur else None)
    return s.Capabilities(
        catalog=catalog,
        scheduler="enabled" if settings.scheduler_enabled else "disabled",
        data_mode=cur["data_mode"] if cur else None,
        current_revision=cur["revision_id"] if cur else None,
        current_revision_published_at=cur["published_at"].strftime("%Y-%m-%dT%H:%M:%SZ") if cur and cur["published_at"] else None,
        latest_snapshot_label=cur["latest_active_label"] if cur else None,
        bootstrap=s.BootstrapState(**{k: boot.get(k) for k in s.BootstrapState.model_fields}),
        api_version=__version__,
        methodology_version=methodology_version(),
    )


@router.get("/status", tags=["service"], response_model=s.StatusOut, summary="State of the data and of the synchronisation")
def status(request: Request) -> s.StatusOut:
    settings = request.app.state.settings
    with request.app.state.engine.connect() as conn:
        return s.StatusOut.model_validate(snap_q.status(conn, settings.scheduler_enabled, settings.catalog_enabled))


@router.get(
    "/metadata",
    tags=["provenance"],
    response_model=s.MetadataOut,
    responses=ERRORS,
    summary="Publisher, licence, rule versions, reference geography and methodology parameters",
)
def metadata(request: Request, revision: Revision = None) -> s.MetadataOut:
    settings = request.app.state.settings
    with request.app.state.engine.connect() as conn:
        rev = resolve_revision(conn, check_revision_param(revision))
    body = snap_q.metadata(rev, settings.operator_contact, __version__)
    return s.MetadataOut(
        dataset_revision=rev.revision_id,
        warnings=[s.Warning(**w) for w in warn(base_warnings(rev))],
        **{**body, "source": s.Source(**source_of(rev))},
    )


@router.get(
    "/snapshots",
    tags=["provenance"],
    response_model=s.SnapshotsOut,
    responses=ERRORS,
    summary="Available versions, coverage calendar, gaps and excluded resources",
)
def snapshots(request: Request, revision: Revision = None) -> Response:
    return report(request, "snapshots", s.SnapshotsOut, revision, {})


@router.get(
    "/dimensions",
    tags=["provenance"],
    response_model=s.DimensionsOut,
    responses=ERRORS,
    summary="Districts, municipalities, sport categories and federations with their names in a version",
)
def dimensions(request: Request, revision: Revision = None, snapshot: SnapshotQ = None) -> Response:
    return report(request, "dimensions", s.DimensionsOut, revision, {"snapshot": snapshot})


@router.get(
    "/geometry/{level}",
    tags=["provenance"],
    responses={**ERRORS, 200: {"content": {"application/geo+json": {}}}},
    summary="Boundaries (GeoJSON, WGS84) built from the official NSI files; properties: code and name only",
)
def geometry(
    request: Request, level: Annotated[str, Path(pattern="^(district|municipality)$")], revision: Revision = None
) -> Response:
    if level not in ("district", "municipality"):
        raise invalid("level", "Unknown level.", allowed=["district", "municipality"])
    explicit = check_revision_param(revision) is not None
    with request.app.state.engine.connect() as conn:
        rev = resolve_revision(conn, check_revision_param(revision))
        key = (rev.revision_id, "geometry", level)
        body = request.app.state.cache.get(key)
        if body is None:
            row = conn.execute(
                text("SELECT geojson FROM core.geo_asset WHERE revision_id = :r AND level = :l"),
                {"r": rev.revision_id, "l": level},
            ).first()
            if row is None:
                raise ApiError(404, "not_found", "No geometry is stored for this revision.")
            body = row[0].encode("utf-8")
            request.app.state.cache.put(key, body)
    return conditional(request, body, "application/geo+json", explicit)
