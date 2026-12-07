"""Conditional catalogue (L-02). With the flag off the route answers 403 and returns no record at all."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Request, Response

from .. import schemas as s
from ..deps import report
from .analytics import ListQ
from .meta import ERRORS, Revision, SnapshotQ

router = APIRouter()


@router.get(
    "/clubs",
    tags=["catalogue"],
    response_model=s.ClubsOut,
    responses={**ERRORS, 403: {"model": s.ErrorBody}},
    summary="Registrations of a version with the allowed fields only (conditional; 403 when disabled)",
)
def clubs(
    request: Request,
    revision: Revision = None,
    snapshot: SnapshotQ = None,
    q: Annotated[str | None, Query(max_length=80, description="Organisation name, 2 to 80 characters")] = None,
    sport: ListQ = None,
    federation: ListQ = None,
    district: Annotated[str | None, Query(max_length=16)] = None,
    municipality: Annotated[str | None, Query(max_length=16)] = None,
    settlement: Annotated[str | None, Query(max_length=5)] = None,
    sort: Annotated[
        str | None, Query(max_length=32, description="name, registration_date, municipality or sport; prefix - for descending")
    ] = None,
    page: Annotated[str | None, Query(max_length=8)] = None,
    page_size: Annotated[str | None, Query(max_length=4, description="25 by default, at most 100")] = None,
) -> Response:
    # never cached: the search text must not be kept in memory as a cache key
    return report(
        request,
        "clubs",
        s.ClubsOut,
        revision,
        {
            "snapshot": snapshot,
            "q": q,
            "sport": sport,
            "federation": federation,
            "district": district,
            "municipality": municipality,
            "settlement": settlement,
            "sort": sort,
            "page": page,
            "page_size": page_size,
        },
        cacheable=False,
    )
