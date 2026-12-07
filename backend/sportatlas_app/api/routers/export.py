"""CSV export of the aggregate reports. Same parameters and validation as the JSON routes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Path, Query, Request, Response

from .. import schemas as s
from ..csv_export import REPORTS, filename, render
from ..deps import build_payload, conditional
from ..errors import ApiError, invalid
from .meta import ERRORS

router = APIRouter()
DESCRIPTION = (
    "Reports: " + ", ".join(sorted(REPORTS)) + ". Each takes the parameters of the matching JSON route "
    "(`region_profile`: level, code; `sport_profile` / `federation_profile`: id). The file holds the WHOLE report: "
    "data columns first (codes and names apart, raw numbers, `status`), then constant metadata columns: "
    "snapshot_label, snapshot_precision, snapshot_b_label, unit, filters, dataset_revision, methodology_version, source, "
    "geo_reference. Unknown geography is a separate row with status=unknown. UTF-8 with BOM, CRLF, RFC 4180. "
    "There is no export of the catalogue."
)


@router.get(
    "/export/{report}.csv",
    tags=["export"],
    description=DESCRIPTION,
    responses={**ERRORS, 200: {"content": {"text/csv": {}}}},
    summary="CSV of an aggregate report",
    response_class=Response,
)
def export(
    request: Request, report: Annotated[str, Path(max_length=40)], revision: Annotated[str | None, Query()] = None
) -> Response:
    if report not in REPORTS:
        raise ApiError(404, "not_found", "Unknown report.", {"reports": sorted(REPORTS)})
    builder, flatten, allowed = REPORTS[report]
    params: dict[str, str | None] = {}
    for key, value in request.query_params.items():
        if key == "revision":
            continue
        if key not in allowed:
            raise invalid(key, "This parameter is not supported by the report.", allowed=sorted(allowed))
        if len(value) > 400:
            raise invalid(key, "The value is too long.")
        params[key] = value
    payload, manifest = build_payload(request, builder, revision, params)
    columns, rows = flatten(payload)
    body = render(columns, rows, payload, manifest)
    return conditional(
        request,
        body,
        "text/csv; charset=utf-8",
        revision is not None,
        {"Content-Disposition": f'attachment; filename="{filename(report, payload)}"'},
    )


__all__ = ["router", "s"]
