"""Aggregate reports. All indicators are computed in SQL on the server; responses carry raw numbers."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Path, Query, Request, Response

from .. import schemas as s
from ..deps import report
from .meta import ERRORS, Revision, SnapshotQ

router = APIRouter()
ListQ = Annotated[
    str | None, Query(max_length=400, description="Identifiers separated by commas (sorted and de-duplicated by the server)")
]
LevelQ = Annotated[str | None, Query(description="district or municipality")]
RegionQ = Annotated[str | None, Query(max_length=16, description="District or municipality code (with `level`)")]
MetricQ = Annotated[str | None, Query(description="registrations, entities, diversity, reach_municipalities, reach_districts")]


@router.get(
    "/overview",
    tags=["reports"],
    response_model=s.OverviewOut,
    responses=ERRORS,
    summary="Six national indicators, top categories, top districts and the national series",
)
def overview(request: Request, revision: Revision = None, snapshot: SnapshotQ = None) -> Response:
    return report(request, "overview", s.OverviewOut, revision, {"snapshot": snapshot})


@router.get(
    "/regions",
    tags=["reports"],
    response_model=s.RegionsOut,
    responses=ERRORS,
    summary="Every territory of a level with an indicator; zero and unknown are kept apart",
)
def regions(
    request: Request,
    revision: Revision = None,
    snapshot: SnapshotQ = None,
    level: LevelQ = "district",
    metric: Annotated[str | None, Query(description="registrations (default), entities or diversity")] = None,
    sport: ListQ = None,
    federation: ListQ = None,
    district: Annotated[str | None, Query(max_length=16, description="Only the municipalities of this district")] = None,
    b: Annotated[str | None, Query(description="Second (later) version: change mode")] = None,
) -> Response:
    return report(
        request,
        "regions",
        s.RegionsOut,
        revision,
        {
            "snapshot": snapshot,
            "level": level,
            "metric": metric,
            "sport": sport,
            "federation": federation,
            "district": district,
            "b": b,
        },
    )


@router.get(
    "/regions/{level}/{code}",
    tags=["reports"],
    response_model=s.RegionProfileOut,
    responses=ERRORS,
    summary="Profile of one district or municipality within the selected filters",
)
def region_profile(
    request: Request,
    level: Annotated[str, Path()],
    code: Annotated[str, Path(max_length=16)],
    revision: Revision = None,
    snapshot: SnapshotQ = None,
    sport: ListQ = None,
    federation: ListQ = None,
) -> Response:
    return report(
        request,
        "region_profile",
        s.RegionProfileOut,
        revision,
        {"level": level, "code": code, "snapshot": snapshot, "sport": sport, "federation": federation},
    )


@router.get(
    "/history",
    tags=["reports"],
    response_model=s.HistoryOut,
    responses=ERRORS,
    summary="Observed series by version or by year (up to 5 series of one dimension); gaps are explicit",
)
def history(
    request: Request,
    revision: Revision = None,
    metric: MetricQ = None,
    from_: Annotated[str | None, Query(alias="from", description="First version label of the range")] = None,
    to: Annotated[str | None, Query(description="Last version label of the range")] = None,
    dim: Annotated[str | None, Query(description="none, region, sport or federation")] = None,
    series: ListQ = None,
    level: LevelQ = None,
    region: RegionQ = None,
    sport: ListQ = None,
    federation: ListQ = None,
    granularity: Annotated[str | None, Query(description="snapshot (default) or year")] = None,
) -> Response:
    return report(
        request,
        "history",
        s.HistoryOut,
        revision,
        {
            "metric": metric,
            "from": from_,
            "to": to,
            "dim": dim,
            "series": series,
            "level": level,
            "region": region,
            "sport": sport,
            "federation": federation,
            "granularity": granularity,
        },
    )


@router.get(
    "/transitions",
    tags=["reports"],
    response_model=s.TransitionOut,
    responses=ERRORS,
    summary="Observed differences between two versions (end states, on the registration key)",
)
def transitions(
    request: Request,
    a: Annotated[str, Query(description="Earlier version label")],
    b: Annotated[str, Query(description="Later version label")],
    revision: Revision = None,
    sport: ListQ = None,
    federation: ListQ = None,
    level: LevelQ = None,
    region: RegionQ = None,
) -> Response:
    return report(
        request,
        "transitions",
        s.TransitionOut,
        revision,
        {"a": a, "b": b, "sport": sport, "federation": federation, "level": level, "region": region},
    )


@router.get(
    "/transitions/consecutive",
    tags=["reports"],
    response_model=s.TransitionsConsecutiveOut,
    responses=ERRORS,
    summary="The same counters for every pair of consecutive versions in a range",
)
def transitions_consecutive(
    request: Request,
    revision: Revision = None,
    from_: Annotated[str | None, Query(alias="from")] = None,
    to: str | None = None,
    sport: ListQ = None,
    federation: ListQ = None,
    level: LevelQ = None,
    region: RegionQ = None,
) -> Response:
    return report(
        request,
        "transitions_consecutive",
        s.TransitionsConsecutiveOut,
        revision,
        {"from": from_, "to": to, "sport": sport, "federation": federation, "level": level, "region": region},
    )


@router.get(
    "/events",
    tags=["reports"],
    response_model=s.EventsOut,
    responses=ERRORS,
    summary="Registrations by their stated date, or unique deletion records with a reliable date",
)
def events(
    request: Request,
    revision: Revision = None,
    type_: Annotated[str | None, Query(alias="type", description="registrations (default) or deletions")] = None,
    granularity: Annotated[str | None, Query(description="year (default) or month")] = None,
    from_: Annotated[str | None, Query(alias="from", description="YYYY or YYYY-MM")] = None,
    to: Annotated[str | None, Query(description="YYYY or YYYY-MM")] = None,
    sport: ListQ = None,
    federation: ListQ = None,
    level: LevelQ = None,
    region: RegionQ = None,
) -> Response:
    return report(
        request,
        "events",
        s.EventsOut,
        revision,
        {
            "type": type_,
            "granularity": granularity,
            "from": from_,
            "to": to,
            "sport": sport,
            "federation": federation,
            "level": level,
            "region": region,
        },
    )


@router.get(
    "/compare",
    tags=["reports"],
    response_model=s.CompareOut,
    responses=ERRORS,
    summary="2 to 5 objects of one kind in a stated common context; optional context rows are never summed",
)
def compare(
    request: Request,
    kind: Annotated[str, Query(description="district, municipality, sport or federation")],
    ids: Annotated[str, Query(max_length=200, description="2 to 5 identifiers separated by commas")],
    revision: Revision = None,
    metric: MetricQ = None,
    snapshot: SnapshotQ = None,
    a: Annotated[str | None, Query(description="Earlier version (with b)")] = None,
    b: Annotated[str | None, Query(description="Later version (with a)")] = None,
    sport: ListQ = None,
    federation: ListQ = None,
    level: LevelQ = None,
    region: RegionQ = None,
    context: Annotated[str | None, Query(description="true adds separately marked context rows")] = None,
) -> Response:
    return report(
        request,
        "compare",
        s.CompareOut,
        revision,
        {
            "kind": kind,
            "ids": ids,
            "metric": metric,
            "snapshot": snapshot,
            "a": a,
            "b": b,
            "sport": sport,
            "federation": federation,
            "level": level,
            "region": region,
            "context": context,
        },
    )


@router.get(
    "/sports", tags=["reports"], response_model=s.CategoryListOut, responses=ERRORS, summary="Sport categories in a version"
)
def sports(
    request: Request,
    revision: Revision = None,
    snapshot: SnapshotQ = None,
    level: LevelQ = None,
    region: RegionQ = None,
    q: Annotated[str | None, Query(max_length=80)] = None,
    sort: str | None = None,
) -> Response:
    return report(
        request,
        "sports",
        s.CategoryListOut,
        revision,
        {"snapshot": snapshot, "level": level, "region": region, "q": q, "sort": sort},
    )


@router.get(
    "/sports/{sport_id}",
    tags=["reports"],
    response_model=s.CategoryProfileOut,
    responses=ERRORS,
    summary="Profile of a sport category",
)
def sport_profile(
    request: Request,
    sport_id: Annotated[str, Path(max_length=16)],
    revision: Revision = None,
    snapshot: SnapshotQ = None,
    level: LevelQ = "district",
) -> Response:
    return report(
        request, "sport_profile", s.CategoryProfileOut, revision, {"id": sport_id, "snapshot": snapshot, "level": level}
    )


@router.get(
    "/federations", tags=["reports"], response_model=s.CategoryListOut, responses=ERRORS, summary="Federations in a version"
)
def federations(
    request: Request,
    revision: Revision = None,
    snapshot: SnapshotQ = None,
    level: LevelQ = None,
    region: RegionQ = None,
    q: Annotated[str | None, Query(max_length=80)] = None,
    sort: str | None = None,
) -> Response:
    return report(
        request,
        "federations",
        s.CategoryListOut,
        revision,
        {"snapshot": snapshot, "level": level, "region": region, "q": q, "sort": sort},
    )


@router.get(
    "/federations/{federation_id}",
    tags=["reports"],
    response_model=s.CategoryProfileOut,
    responses=ERRORS,
    summary="Profile of a federation (identified by its registry prefix)",
)
def federation_profile(
    request: Request,
    federation_id: Annotated[str, Path(max_length=16)],
    revision: Revision = None,
    snapshot: SnapshotQ = None,
    level: LevelQ = "district",
) -> Response:
    return report(
        request, "federation_profile", s.CategoryProfileOut, revision, {"id": federation_id, "snapshot": snapshot, "level": level}
    )
