"""Comparison of 2-5 objects of one kind in a stated common context (FR-C01..C04)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection

from ..api.errors import ApiError, invalid
from .context import Dimensions, Snapshot
from .filters import Filters
from .metrics import METRICS, change, kpis, share

KINDS = ("district", "municipality", "sport", "federation")
MIN_TARGETS, MAX_TARGETS = 2, 5
ALL_METRICS = list(METRICS)


def check_ids(dims: Dimensions, kind: str, ids: tuple[str, ...], minimum: int = MIN_TARGETS) -> None:
    if len(ids) > MAX_TARGETS:
        raise ApiError(
            422,
            "too_many_targets",
            f"At most {MAX_TARGETS} objects can be compared.",
            {"parameter": "ids", "limit": MAX_TARGETS, "received": len(ids)},
        )
    if len(ids) < minimum:
        raise invalid("ids", f"At least {minimum} objects are required.", minimum=minimum)
    known = {
        "district": dims.districts,
        "municipality": dims.municipalities,
        "sport": dims.sports,
        "federation": dims.federations,
    }[kind]
    for i in ids:
        if i not in known:  # type: ignore[operator]
            raise invalid("ids", f"Unknown {kind} identifier.", value=i)


def _name(dims: Dimensions, kind: str, ident: str) -> str:
    if kind == "district":
        return dims.districts[ident]
    if kind == "municipality":
        return dims.municipalities[ident][0]
    if kind == "sport":
        return dims.sports[ident]["canonical_name"]
    return dims.federations[ident]["canonical_name"]


def _selection(kind: str, ident: str, context: Filters) -> Filters:
    if kind in ("district", "municipality"):
        return Filters(context.sports, context.federations, kind, ident)
    if kind == "sport":
        return Filters((ident,), context.federations, context.level, context.region)
    return Filters(context.sports, (ident,), context.level, context.region)


def _measure(conn: Connection, revision_id: str, snap: Snapshot, sel: Filters, denominator: int) -> dict[str, Any]:
    k = kpis(conn, revision_id, snap.snapshot_id, sel)
    return {
        **{m: k[m] for m in ALL_METRICS},
        "entities_unknown": k["entities_unknown"],
        "share": share(k["registrations"], denominator),
    }


def compare(
    conn: Connection,
    revision_id: str,
    dims: Dimensions,
    kind: str,
    ids: tuple[str, ...],
    context: Filters,
    snap: Snapshot,
    b: Snapshot | None,
    with_context: bool,
) -> dict[str, Any]:
    """Every indicator for every object. Context rows are separate and are never summed with targets."""
    # the stated scope of the registry: the whole context selection before it is split by the compared dimension
    denom_a = kpis(conn, revision_id, snap.snapshot_id, context)["registrations"]
    denom_b = kpis(conn, revision_id, b.snapshot_id, context)["registrations"] if b else None

    def row(role: str, ident: str | None, name: str, sel: Filters, kind_of: str) -> dict[str, Any]:
        a_vals = _measure(conn, revision_id, snap, sel, denom_a)
        out: dict[str, Any] = {"id": ident, "name": name, "kind": kind_of, "role": role, "values": a_vals}
        if b is not None:
            b_vals = _measure(conn, revision_id, b, sel, denom_b or 0)
            out["values_b"] = b_vals
            out["changes"] = {m: change(a_vals[m], b_vals[m]) for m in ALL_METRICS}
        return out

    data = [row("target", i, _name(dims, kind, i), _selection(kind, i, context), kind) for i in ids]
    if with_context:
        seen: set[str] = set()
        if kind == "municipality":
            for i in ids:
                parent = dims.municipalities[i][1]
                if parent not in seen:
                    seen.add(parent)
                    data.append(
                        row("context", parent, dims.districts[parent], _selection("district", parent, context), "district")
                    )
        if kind in ("district", "municipality"):
            data.append(row("context", None, "", Filters(context.sports, context.federations), "country"))
        else:
            data.append(row("context", None, "", context, "selection"))
    return {"data": data, "denominator": {"a": denom_a, "b": denom_b}}
