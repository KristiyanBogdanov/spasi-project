"""Conditional catalogue (L-02): registrations of one version with the allowed fields only.

Allowed: organisation name, sport category, federation, district, municipality, settlement and the
registration date. Never: registration number, EIK, address, contacts, representatives, benefit type,
deletion text, surrogate keys.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, text

from ..api.errors import ApiError, invalid
from .context import Dimensions, Revision, Snapshot
from .filters import Filters

SORTS = {  # fixed dictionary: sort keys never come from input text
    "name": "lower(c.display_name) {dir} NULLS LAST, f.row_no",
    "registration_date": "f.registration_date {dir} NULLS LAST, f.row_no",
    "municipality": "m.name {dir} NULLS LAST, lower(c.display_name), f.row_no",
    "sport": "sl.label {dir}, lower(c.display_name), f.row_no",
}
MAX_PAGE_SIZE = 100


def catalog_available(conn: Connection, enabled: bool, revision_id: str | None) -> bool:
    if not enabled or revision_id is None:
        return False
    return bool(
        conn.execute(text("SELECT EXISTS (SELECT 1 FROM catalog.club_name WHERE revision_id = :r)"), {"r": revision_id}).scalar()
    )


def require_catalog(conn: Connection, enabled: bool, rev: Revision) -> None:
    """The server refuses by itself; hiding the menu entry is never the safeguard."""
    if not enabled:
        raise ApiError(403, "feature_disabled", "The club catalogue is disabled in this installation.", {"feature": "catalog"})
    if not catalog_available(conn, enabled, rev.revision_id):
        raise ApiError(
            403,
            "feature_disabled",
            "The club catalogue is available for the current revision only.",
            {"feature": "catalog", "current_revision": rev.current_revision_id},
        )


def _like(q: str) -> str:
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def search(
    conn: Connection,
    rev: Revision,
    dims: Dimensions,
    snap: Snapshot,
    filters: Filters,
    q: str | None,
    district: str | None,
    municipality: str | None,
    settlement: str | None,
    sort: str,
    descending: bool,
    page: int,
    page_size: int,
) -> dict[str, Any]:
    if sort not in SORTS:
        raise invalid("sort", "Unknown sort key.", allowed=sorted(SORTS))
    where, params = filters.where()
    params = {"rev": rev.revision_id, "snap": snap.snapshot_id, **params}
    extra = []
    if q:
        extra.append("AND c.display_name ILIKE :q ESCAPE '\\' AND NOT c.withheld")
        params["q"] = _like(q)
    if district:
        extra.append("AND f.district_code = :district")
        params["district"] = district
    if municipality:
        extra.append("AND f.municipality_code = :municipality")
        params["municipality"] = municipality
    if settlement:
        extra.append("AND f.settlement_code = :settlement")
        params["settlement"] = settlement
    base = f"""
        FROM core.registration_fact f
        LEFT JOIN catalog.club_name c ON c.revision_id = f.revision_id AND c.reg_key = f.reg_key AND c.name_rev = f.name_rev
        LEFT JOIN core.municipality m ON m.revision_id = f.revision_id AND m.code = f.municipality_code
        LEFT JOIN core.district d ON d.revision_id = f.revision_id AND d.code = f.district_code
        LEFT JOIN core.settlement st ON st.revision_id = f.revision_id AND st.ekatte = f.settlement_code
        LEFT JOIN core.sport_snapshot_label sl ON sl.revision_id = f.revision_id AND sl.snapshot_id = f.snapshot_id AND sl.sport_id = f.sport_id
        LEFT JOIN core.federation_snapshot_label fl ON fl.revision_id = f.revision_id AND fl.snapshot_id = f.snapshot_id
             AND fl.federation_id = f.federation_id
        WHERE f.revision_id = :rev AND f.snapshot_id = :snap {where} {" ".join(extra)}
    """  # noqa: S608 - fixed joins; every value is a bound parameter
    total = int(conn.execute(text("SELECT count(*) " + base), params).scalar() or 0)
    order = SORTS[sort].format(dir="DESC" if descending else "ASC")
    data = (
        conn.execute(
            text(
                "SELECT CASE WHEN c.withheld THEN NULL ELSE c.display_name END AS name, coalesce(c.withheld, false) AS name_withheld, "
                "(c.reg_key IS NULL) AS name_unavailable, f.sport_id, sl.label AS sport, f.federation_id, fl.label AS federation, "
                "f.district_code, d.name AS district, f.municipality_code, m.name AS municipality, f.settlement_code, "
                "st.kind AS settlement_kind, st.name AS settlement, f.registration_date "
                + base
                + f" ORDER BY {order} LIMIT :limit OFFSET :offset"
            ),  # noqa: S608
            {**params, "limit": page_size, "offset": (page - 1) * page_size},
        )
        .mappings()
        .all()
    )
    items = [
        {**dict(r), "registration_date": r["registration_date"].isoformat() if r["registration_date"] else None} for r in data
    ]
    return {
        "data": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": (total + page_size - 1) // page_size if total else 0,
    }
