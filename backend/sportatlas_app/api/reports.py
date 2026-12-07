"""Report builders shared by the JSON routes and the CSV export, so both always carry the same numbers.

Every builder validates its parameters before any SQL and returns the full response payload.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Connection

from ..config import Settings
from ..domain import clubs as clubs_q
from ..domain import compare as compare_q
from ..domain import events as events_q
from ..domain import history as history_q
from ..domain import sports as sports_q
from ..domain import transitions as transitions_q
from ..domain.context import Dimensions, Revision, Snapshot, resolve_pair, resolve_snapshot
from ..domain.filters import Filters, build_filters, check_level, check_region, parse_list
from ..domain.metrics import ATLAS_METRICS, METRICS, check_metric, kpis
from ..domain.regions import region_series, regions_table, snapshot_labels, top_groups
from ..domain.snapshots import snapshots as snapshots_q
from ..methodology import load_methodology, methodology_version
from .errors import invalid, not_found

P = dict[str, str | None]

WARNING_TEXT = {
    "initial_fill_period": "Versions up to the end of the initial fill period mostly reflect the filling of the new "
    "register with existing clubs (an interpretation, not a recorded fact).",
    "gap_in_range": "The range contains intervals without published versions; lines are broken there and nothing is interpolated.",
    "month_precision": "Some versions are dated to a month only; their position on the axis is a convention.",
    "duplicate_snapshot": "At least one version is byte-identical to another version published under a different label.",
    "scope_change": "A selected category changed its scope over time; earlier versions cover the narrower scope.",
    "unknown_geography_present": "Some registrations have no established municipality; zero values mean 'no established registration'.",
    "historical_on_reference_boundaries": "Historical data are shown on the reference boundaries, not on the boundaries of each year.",
    "incomplete_current_year": "The latest year is incomplete; its value is the last published version, not a year-end value.",
    "degraded_revision": "This revision was published without one or more resources; see the status for details.",
    "fixture_data": "Demonstration data: synthetic, not from the registry.",
}


@dataclass
class Ctx:
    conn: Connection
    settings: Settings
    rev: Revision
    dims: Dimensions


def warn(codes: list[str]) -> list[dict[str, str]]:
    seen: list[str] = []
    for c in codes:
        if c not in seen:
            seen.append(c)
    return [{"code": c, "message": WARNING_TEXT[c]} for c in seen]


def base_warnings(rev: Revision) -> list[str]:
    out = []
    if rev.degraded:
        out.append("degraded_revision")
    if rev.data_mode == "fixture":
        out.append("fixture_data")
    return out


def source_of(rev: Revision) -> dict[str, Any]:
    return dict(rev.manifest.get("source") or {})


def envelope(
    ctx: Ctx,
    *,
    snapshot: Snapshot | None = None,
    a: Snapshot | None = None,
    b: Snapshot | None = None,
    filters: Filters | None = None,
    metric: str | None = None,
    warnings: list[str] | None = None,
    **extra: Any,
) -> dict[str, Any]:
    return {
        "dataset_revision": ctx.rev.revision_id,
        "snapshot": snapshot.public() if snapshot else None,
        "a": a.public() if a else None,
        "b": b.public() if b else None,
        "filters": (filters or Filters()).public(),
        "metric": metric,
        "unit": METRICS[metric][1] if metric else None,
        "methodology_version": methodology_version(),
        "warnings": warn(base_warnings(ctx.rev) + (warnings or [])),
        "source": source_of(ctx.rev),
        **extra,
    }


def _scope_warning(ctx: Ctx, sports: tuple[str, ...], federations: tuple[str, ...] = ()) -> list[str]:
    ids = set(sports) | {ctx.dims.federations[f]["sport_id"] for f in federations}
    return ["scope_change"] if any(ctx.dims.sports[s]["comparability"] == "scope_changed" for s in ids) else []


def _series_warnings(snaps: list[Snapshot]) -> list[str]:
    out = []
    fill = history_q.initial_fill_until()
    if any(history_q.month_of(s) <= fill for s in snaps):
        out.append("initial_fill_period")
    if history_q.gap_intervals(snaps):
        out.append("gap_in_range")
    if any(s.precision == "month" for s in snaps):
        out.append("month_precision")
    if any(s.duplicate_of for s in snaps):
        out.append("duplicate_snapshot")
    return out


def _flag(value: str | None, param: str, default: bool = False) -> bool:
    if value is None or value == "":
        return default
    if value.lower() in ("true", "1"):
        return True
    if value.lower() in ("false", "0"):
        return False
    raise invalid(param, "Expected true or false.")


def _choice(value: str | None, param: str, allowed: tuple[str, ...], default: str) -> str:
    if value is None or value == "":
        return default
    if value not in allowed:
        raise invalid(param, "Unsupported value.", allowed=list(allowed))
    return value


# ------------------------------------------------------------------------------------------------
def snapshots(ctx: Ctx, p: P) -> dict[str, Any]:
    return envelope(ctx, data=snapshots_q(ctx.conn, ctx.rev, ctx.dims))


def dimensions(ctx: Ctx, p: P) -> dict[str, Any]:
    snap = resolve_snapshot(ctx.dims, p.get("snapshot"))
    return envelope(ctx, snapshot=snap, data=sports_q.dimension_options(ctx.conn, ctx.rev.revision_id, ctx.dims, snap))


def overview(ctx: Ctx, p: P) -> dict[str, Any]:
    snap = resolve_snapshot(ctx.dims, p.get("snapshot"))
    rid = ctx.rev.revision_id
    top_n = int(load_methodology()["top_n"])
    k = kpis(ctx.conn, rid, snap.snapshot_id, Filters())
    k["municipalities_total"] = len(ctx.dims.municipalities)
    k["municipalities_without"] = len(ctx.dims.municipalities) - k["reach_municipalities"]
    k["districts_total"] = len(ctx.dims.districts)
    snaps = ctx.dims.active
    hist = history_q.series(ctx.conn, rid, ctx.dims, "registrations", Filters(), "none", None, (), snaps, "snapshot")
    data = {
        "kpis": k,
        "top_sports": top_groups(
            ctx.conn, rid, snap.snapshot_id, "sport", Filters(), top_n, snapshot_labels(ctx.conn, rid, snap.snapshot_id, "sport")
        ),
        "top_districts": top_groups(ctx.conn, rid, snap.snapshot_id, "district", Filters(), top_n, ctx.dims.districts),
        "history": hist,
    }
    warnings = _series_warnings(snaps) + (["unknown_geography_present"] if k["unknown_municipality_records"] else [])
    return envelope(ctx, snapshot=snap, metric="registrations", warnings=warnings, data=data)


def regions(ctx: Ctx, p: P) -> dict[str, Any]:
    level = check_level(p.get("level") or "district", required=True)
    assert level is not None
    metric = check_metric(p.get("metric"), ATLAS_METRICS)
    filters = build_filters(ctx.dims, p.get("sport"), p.get("federation"))
    district = p.get("district") or None
    if district:
        if level != "municipality":
            raise invalid("district", "The district restriction applies to level=municipality only.")
        check_region(ctx.dims, "district", district, "district")
    snap = resolve_snapshot(ctx.dims, p.get("snapshot"))
    b = None
    if p.get("b"):
        b = resolve_snapshot(ctx.dims, p.get("b"), "b")
        if snap.seq >= b.seq:
            raise invalid("b", "Version b must be later than the first version.", a=snap.label, b=b.label)
    table = regions_table(ctx.conn, ctx.rev.revision_id, ctx.dims, snap, level, metric, filters, district, b)
    warnings = ["historical_on_reference_boundaries"] if snap.label != ctx.dims.latest.label or b else []
    if table["unknown_geography_records"] or (b and table["unknown_b"]["records"]):
        warnings.append("unknown_geography_present")
    warnings += _scope_warning(ctx, filters.sports, filters.federations) if b else []
    if b:
        return envelope(
            ctx, a=snap, b=b, filters=filters, metric=metric, warnings=warnings, level=level, district=district, **table
        )
    return envelope(
        ctx, snapshot=snap, filters=filters, metric=metric, warnings=warnings, level=level, district=district, **table
    )


def region_profile(ctx: Ctx, p: P) -> dict[str, Any]:
    level = check_level(p.get("level"), required=True)
    assert level is not None
    code = p.get("code") or ""
    known = ctx.dims.districts if level == "district" else ctx.dims.municipalities
    if code not in known:
        raise not_found(f"Unknown {level} code.")
    snap = resolve_snapshot(ctx.dims, p.get("snapshot"))
    base = build_filters(ctx.dims, p.get("sport"), p.get("federation"))
    sel = Filters(base.sports, base.federations, level, code)
    rid = ctx.rev.revision_id
    k = kpis(ctx.conn, rid, snap.snapshot_id, sel)
    children = None
    unknown = 0
    if level == "district":
        table = regions_table(ctx.conn, rid, ctx.dims, snap, "municipality", "registrations", base, code)
        children = [{"code": r["code"], "name": r["name"], "value": r["value"], "status": r["status"]} for r in table["data"]]
        unknown = table["unknown_geography_records"]
        k["municipalities_total"] = len(children)
        k["municipalities_without"] = sum(1 for c in children if c["value"] == 0)
        name, parent = ctx.dims.districts[code], None
    else:
        name, parent_code = ctx.dims.municipalities[code]
        parent = {"code": parent_code, "name": ctx.dims.districts[parent_code]}
    data = {
        "level": level,
        "code": code,
        "name": name,
        "parent": parent,
        "kpis": k,
        "top_sports": top_groups(
            ctx.conn, rid, snap.snapshot_id, "sport", sel, 10, snapshot_labels(ctx.conn, rid, snap.snapshot_id, "sport")
        ),
        "top_federations": top_groups(
            ctx.conn, rid, snap.snapshot_id, "federation", sel, 10, snapshot_labels(ctx.conn, rid, snap.snapshot_id, "federation")
        ),
        "history": region_series(ctx.conn, rid, ctx.dims, sel),
        "municipalities": children,
        "unknown_geography_records": unknown,
    }
    warnings = ["historical_on_reference_boundaries"] + (["unknown_geography_present"] if unknown else [])
    return envelope(ctx, snapshot=snap, filters=sel, metric="registrations", warnings=warnings, data=data)


def history(ctx: Ctx, p: P) -> dict[str, Any]:
    metric = check_metric(p.get("metric"))
    dim = _choice(p.get("dim"), "dim", ("none", "region", "sport", "federation"), "none")
    granularity = _choice(p.get("granularity"), "granularity", ("snapshot", "year"), "snapshot")
    start = resolve_snapshot(ctx.dims, p.get("from"), "from") if p.get("from") else None
    end = resolve_snapshot(ctx.dims, p.get("to"), "to") if p.get("to") else None
    if start and end and start.seq > end.seq:
        raise invalid("from", "The start of the range must not be later than its end.")
    ids = parse_list(p.get("series"), "series", limit=compare_q.MAX_TARGETS)
    level = check_level(p.get("level"))
    if dim == "none":
        if ids:
            raise invalid("series", "Series need a dimension (dim=region, sport or federation).")
        filters = build_filters(ctx.dims, p.get("sport"), p.get("federation"), level, p.get("region"))
    elif dim == "region":
        level = check_level(level, required=True)
        assert level is not None
        if p.get("region"):
            raise invalid("region", "With dim=region the regions are given in 'series'.")
        compare_q.check_ids(ctx.dims, level, ids, minimum=1)
        filters = build_filters(ctx.dims, p.get("sport"), p.get("federation"))
    elif dim == "sport":
        if p.get("sport"):
            raise invalid("sport", "With dim=sport the categories are given in 'series'.")
        compare_q.check_ids(ctx.dims, "sport", ids, minimum=1)
        filters = build_filters(ctx.dims, None, p.get("federation"), level, p.get("region"))
    else:
        if p.get("federation"):
            raise invalid("federation", "With dim=federation the federations are given in 'series'.")
        compare_q.check_ids(ctx.dims, "federation", ids, minimum=1)
        filters = build_filters(ctx.dims, p.get("sport"), None, level, p.get("region"))
    snaps = history_q.in_range(ctx.dims, start, end)
    data = history_q.series(ctx.conn, ctx.rev.revision_id, ctx.dims, metric, filters, dim, level, ids, snaps, granularity)
    warnings = _series_warnings(snaps)
    if dim == "region" or filters.region:
        warnings.append("historical_on_reference_boundaries")
    warnings += _scope_warning(
        ctx, ids if dim == "sport" else filters.sports, ids if dim == "federation" else filters.federations
    )
    if granularity == "year":
        warnings.append("incomplete_current_year")
    return envelope(
        ctx,
        filters=filters,
        metric=metric,
        warnings=warnings,
        dim=dim,
        level=level if dim == "region" else filters.level,
        granularity=granularity,
        range={"from": snaps[0].label if snaps else None, "to": snaps[-1].label if snaps else None},
        data=data,
    )


def transitions(ctx: Ctx, p: P) -> dict[str, Any]:
    a, b = resolve_pair(ctx.dims, p.get("a"), p.get("b"))
    filters = build_filters(ctx.dims, p.get("sport"), p.get("federation"), check_level(p.get("level")), p.get("region"))
    data = transitions_q.transition(ctx.conn, ctx.rev.revision_id, a, b, filters)
    warnings = (["gap_in_range"] if data["gap"] else []) + (["historical_on_reference_boundaries"] if filters.region else [])
    warnings += _scope_warning(ctx, filters.sports, filters.federations)
    return envelope(ctx, a=a, b=b, filters=filters, metric="registrations", warnings=warnings, data=data)


def transitions_consecutive(ctx: Ctx, p: P) -> dict[str, Any]:
    start = resolve_snapshot(ctx.dims, p.get("from"), "from") if p.get("from") else None
    end = resolve_snapshot(ctx.dims, p.get("to"), "to") if p.get("to") else None
    if start and end and start.seq > end.seq:
        raise invalid("from", "The start of the range must not be later than its end.")
    filters = build_filters(ctx.dims, p.get("sport"), p.get("federation"), check_level(p.get("level")), p.get("region"))
    snaps = history_q.in_range(ctx.dims, start, end)
    data = transitions_q.consecutive(ctx.conn, ctx.rev.revision_id, snaps, filters)
    warnings = ["gap_in_range"] if any(d["gap"] for d in data) else []
    return envelope(
        ctx,
        filters=filters,
        metric="registrations",
        warnings=warnings,
        range={"from": snaps[0].label if snaps else None, "to": snaps[-1].label if snaps else None},
        data=data,
    )


def events(ctx: Ctx, p: P) -> dict[str, Any]:
    kind = _choice(p.get("type"), "type", ("registrations", "deletions"), "registrations")
    granularity = _choice(p.get("granularity"), "granularity", ("month", "year"), "year")
    p_from, p_to = events_q.check_period(p.get("from"), "from"), events_q.check_period(p.get("to"), "to")
    if p_from and p_to and p_from[:4] > p_to[:4]:
        raise invalid("from", "The start of the range must not be later than its end.")
    if kind == "deletions":
        if p.get("region") or p.get("level"):
            raise invalid("region", "A geographic filter is not available for deletions: the lists carry no reliable geography.")
        filters = build_filters(ctx.dims, p.get("sport"), p.get("federation"), allow_region=False)
        data = events_q.deletions(ctx.conn, ctx.rev.revision_id, ctx.dims, granularity, filters, p_from, p_to)
        warnings = ["incomplete_current_year"]
    else:
        filters = build_filters(ctx.dims, p.get("sport"), p.get("federation"), check_level(p.get("level")), p.get("region"))
        data = events_q.registrations(ctx.conn, ctx.rev.revision_id, ctx.dims, granularity, filters, p_from, p_to)
        warnings = ["initial_fill_period", "gap_in_range", "incomplete_current_year"]
        if filters.region:
            warnings.append("historical_on_reference_boundaries")
    return envelope(
        ctx,
        filters=filters,
        metric="registrations" if kind == "registrations" else None,
        warnings=warnings,
        type=kind,
        granularity=granularity,
        data=data,
    )


def compare(ctx: Ctx, p: P) -> dict[str, Any]:
    kind = _choice(p.get("kind"), "kind", compare_q.KINDS, "district")
    if not p.get("kind"):
        raise invalid("kind", "A kind is required.", allowed=list(compare_q.KINDS))
    ids = parse_list(p.get("ids"), "ids", limit=compare_q.MAX_TARGETS)
    compare_q.check_ids(ctx.dims, kind, ids)
    metric = check_metric(p.get("metric"))
    with_context = _flag(p.get("context"), "context")
    if kind in ("district", "municipality"):
        if p.get("region"):
            raise invalid("region", "Regions are the compared objects here; use 'ids'.")
        context = build_filters(ctx.dims, p.get("sport"), p.get("federation"))
    elif kind == "sport":
        if p.get("sport"):
            raise invalid("sport", "Sport categories are the compared objects here; use 'ids'.")
        context = build_filters(ctx.dims, None, p.get("federation"), check_level(p.get("level")), p.get("region"))
    else:
        if p.get("federation"):
            raise invalid("federation", "Federations are the compared objects here; use 'ids'.")
        context = build_filters(ctx.dims, p.get("sport"), None, check_level(p.get("level")), p.get("region"))
    warnings: list[str] = []
    if p.get("a") or p.get("b"):
        if p.get("snapshot"):
            raise invalid("snapshot", "Use either 'snapshot' or the pair 'a' and 'b'.")
        a, b = resolve_pair(ctx.dims, p.get("a"), p.get("b"))
        result = compare_q.compare(ctx.conn, ctx.rev.revision_id, ctx.dims, kind, ids, context, a, b, with_context)
        warnings += _scope_warning(
            ctx, ids if kind == "sport" else context.sports, ids if kind == "federation" else context.federations
        )
        if history_q.gap_intervals([a, b]):
            warnings.append("gap_in_range")
        if kind in ("district", "municipality") or context.region:
            warnings.append("historical_on_reference_boundaries")
        return envelope(
            ctx,
            a=a,
            b=b,
            filters=context,
            metric=metric,
            warnings=warnings,
            kind=kind,
            ids=list(ids),
            context=with_context,
            **result,
        )
    snap = resolve_snapshot(ctx.dims, p.get("snapshot"))
    result = compare_q.compare(ctx.conn, ctx.rev.revision_id, ctx.dims, kind, ids, context, snap, None, with_context)
    return envelope(
        ctx,
        snapshot=snap,
        filters=context,
        metric=metric,
        warnings=warnings,
        kind=kind,
        ids=list(ids),
        context=with_context,
        **result,
    )


def _category_list(ctx: Ctx, p: P, kind: str) -> dict[str, Any]:
    snap = resolve_snapshot(ctx.dims, p.get("snapshot"))
    filters = build_filters(ctx.dims, None, None, check_level(p.get("level")), p.get("region"))
    q = p.get("q")
    if q is not None and len(q) > 80:
        raise invalid("q", "The search text is limited to 80 characters.")
    sort = _choice(p.get("sort"), "sort", sports_q.SORTS, "registrations")
    result = sports_q.listing(ctx.conn, ctx.rev.revision_id, ctx.dims, snap, kind, filters, q, sort)
    warnings = ["historical_on_reference_boundaries"] if filters.region and snap.label != ctx.dims.latest.label else []
    return envelope(ctx, snapshot=snap, filters=filters, metric="registrations", warnings=warnings, **result)


def sports(ctx: Ctx, p: P) -> dict[str, Any]:
    return _category_list(ctx, p, "sport")


def federations(ctx: Ctx, p: P) -> dict[str, Any]:
    return _category_list(ctx, p, "federation")


def _category_profile(ctx: Ctx, p: P, kind: str) -> dict[str, Any]:
    snap = resolve_snapshot(ctx.dims, p.get("snapshot"))
    level = check_level(p.get("level") or "district", required=True)
    assert level is not None
    ident = p.get("id") or ""
    data = sports_q.profile(ctx.conn, ctx.rev.revision_id, ctx.dims, snap, kind, ident, level)
    sel = Filters((ident,), ()) if kind == "sport" else Filters((), (ident,))
    warnings = _series_warnings(ctx.dims.active) + _scope_warning(ctx, sel.sports, sel.federations)
    if data["unknown_geography_records"]:
        warnings.append("unknown_geography_present")
    warnings.append("historical_on_reference_boundaries")
    return envelope(ctx, snapshot=snap, filters=sel, metric="registrations", warnings=warnings, data=data)


def sport_profile(ctx: Ctx, p: P) -> dict[str, Any]:
    return _category_profile(ctx, p, "sport")


def federation_profile(ctx: Ctx, p: P) -> dict[str, Any]:
    return _category_profile(ctx, p, "federation")


def clubs(ctx: Ctx, p: P) -> dict[str, Any]:
    clubs_q.require_catalog(ctx.conn, ctx.settings.catalog_enabled, ctx.rev)
    snap = resolve_snapshot(ctx.dims, p.get("snapshot"))
    filters = build_filters(ctx.dims, p.get("sport"), p.get("federation"))
    q = (p.get("q") or "").strip() or None
    if q is not None and not 2 <= len(q) <= 80:
        raise invalid("q", "The search text must be between 2 and 80 characters.")
    district, municipality, settlement = p.get("district") or None, p.get("municipality") or None, p.get("settlement") or None
    if district:
        check_region(ctx.dims, "district", district, "district")
    if municipality:
        check_region(ctx.dims, "municipality", municipality, "municipality")
    if settlement and not (len(settlement) == 5 and settlement.isdigit()):
        raise invalid("settlement", "A settlement is identified by its five-digit EKATTE code.")
    try:
        page, page_size = int(p.get("page") or 1), int(p.get("page_size") or 25)
    except ValueError as exc:
        raise invalid("page", "Page and page size must be integers.") from exc
    if page < 1 or page > 100000:
        raise invalid("page", "The page number is out of range.")
    if page_size < 1 or page_size > clubs_q.MAX_PAGE_SIZE:
        raise invalid("page_size", f"The page size must be between 1 and {clubs_q.MAX_PAGE_SIZE}.", maximum=clubs_q.MAX_PAGE_SIZE)
    sort_raw = p.get("sort") or "name"
    descending = sort_raw.startswith("-")
    result = clubs_q.search(
        ctx.conn,
        ctx.rev,
        ctx.dims,
        snap,
        filters,
        q,
        district,
        municipality,
        settlement,
        sort_raw.lstrip("-"),
        descending,
        page,
        page_size,
    )
    return envelope(ctx, snapshot=snap, filters=filters, **result)


BUILDERS: dict[str, Callable[[Ctx, P], dict[str, Any]]] = {
    "snapshots": snapshots,
    "dimensions": dimensions,
    "overview": overview,
    "regions": regions,
    "region_profile": region_profile,
    "history": history,
    "transitions": transitions,
    "transitions_consecutive": transitions_consecutive,
    "events": events,
    "compare": compare,
    "sports": sports,
    "federations": federations,
    "sport_profile": sport_profile,
    "federation_profile": federation_profile,
    "clubs": clubs,
}
