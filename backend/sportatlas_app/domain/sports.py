"""Sport categories and federations: lists and profiles (FR-S01..S04). They are two different dimensions."""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection

from ..api.errors import not_found
from .context import Dimensions, Snapshot
from .filters import LEVEL_COLUMN, Filters
from .metrics import UNKNOWN_SPORT, kpis, rows, share
from .regions import region_series, regions_table, snapshot_labels, top_groups

COLUMN = {"sport": "sport_id", "federation": "federation_id"}
SORTS = ("registrations", "name", "entities", "share", "districts", "municipalities")


def listing(
    conn: Connection, revision_id: str, dims: Dimensions, snap: Snapshot, kind: str, filters: Filters, q: str | None, sort: str
) -> dict[str, Any]:
    """One row per category/federation present in the version; the share is of the selected scope."""
    column = COLUMN[kind]
    where, params = filters.where()
    data = {
        r["id"]: r
        for r in rows(
            conn,
            f"SELECT f.{column} AS id, count(*) AS registrations, count(DISTINCT f.entity_key) AS entities, "  # noqa: S608
            f"count(DISTINCT f.district_code) AS districts, count(DISTINCT f.municipality_code) AS municipalities "
            f"FROM core.registration_fact f WHERE f.revision_id = :rev AND f.snapshot_id = :snap {where} GROUP BY 1",
            {"rev": revision_id, "snap": snap.snapshot_id, **params},
        )
    }
    labels = snapshot_labels(conn, revision_id, snap.snapshot_id, kind)  # ids present in the version nationally
    denominator = kpis(conn, revision_id, snap.snapshot_id, filters)["registrations"]
    catalog = dims.sports if kind == "sport" else dims.federations
    needle = (q or "").strip().lower()
    out = []
    for ident, label in labels.items():
        meta = catalog[ident]
        if needle and needle not in label.lower() and needle not in meta["canonical_name"].lower() and needle not in ident:
            continue
        r = data.get(ident)
        n = int(r["registrations"]) if r else 0
        item: dict[str, Any] = {
            "id": ident,
            "name": label,
            "canonical_name": meta["canonical_name"],
            "registrations": n,
            "entities": int(r["entities"]) if r else 0,
            "share": share(n, denominator),
            "districts": int(r["districts"]) if r else 0,
            "municipalities": int(r["municipalities"]) if r else 0,
            "comparability": meta["comparability"],
            "status": "observed" if n else "zero",
        }
        if kind == "federation":
            item["sport_id"] = meta["sport_id"]
            item["sport_name"] = dims.sports[meta["sport_id"]]["canonical_name"]
            item["same_name_federation_ids"] = [x for x in (meta["same_name_federation_ids"] or "").split("|") if x]
        out.append(item)
    if sort == "name":
        out.sort(key=lambda r: (r["name"].lower(), r["id"]))
    else:
        key = sort if sort in SORTS else "registrations"
        out.sort(key=lambda r: (-(r[key] or 0), r["id"]))
    return {"data": out, "denominator": denominator, "total_items": len(out)}


def name_history(conn: Connection, revision_id: str, dims: Dimensions, kind: str, ident: str) -> list[dict[str, Any]]:
    """Every name under which the object was written, with the first and last version it was seen."""
    table = "core.sport_snapshot_label" if kind == "sport" else "core.federation_snapshot_label"
    data = rows(
        conn,
        f"SELECT l.label, min(s.seq) AS first_seq, max(s.seq) AS last_seq, count(*) AS versions FROM {table} l "  # noqa: S608
        f"JOIN core.snapshot s ON s.revision_id = l.revision_id AND s.snapshot_id = l.snapshot_id "
        f"WHERE l.revision_id = :rev AND l.{COLUMN[kind]} = :id GROUP BY l.label ORDER BY 2",
        {"rev": revision_id, "id": ident},
    )
    by_seq = {s.seq: s for s in dims.active}
    return [
        {
            "label": r["label"],
            "first": by_seq[r["first_seq"]].public(),
            "last": by_seq[r["last_seq"]].public(),
            "versions": int(r["versions"]),
        }
        for r in data
    ]


def profile(
    conn: Connection, revision_id: str, dims: Dimensions, snap: Snapshot, kind: str, ident: str, level: str
) -> dict[str, Any]:
    catalog = dims.sports if kind == "sport" else dims.federations
    if ident not in catalog:
        raise not_found(f"Unknown {kind} identifier.")
    meta = catalog[ident]
    sel = Filters((ident,), ()) if kind == "sport" else Filters((), (ident,))
    k = kpis(conn, revision_id, snap.snapshot_id, sel)
    national = kpis(conn, revision_id, snap.snapshot_id, Filters())["registrations"]
    labels = snapshot_labels(conn, revision_id, snap.snapshot_id, kind)
    table = regions_table(conn, revision_id, dims, snap, level, "registrations", sel)
    names = history = name_history(conn, revision_id, dims, kind, ident)
    del history
    changed_at = None
    if len(names) > 1:
        changed_at = names[-1]["first"]
    out: dict[str, Any] = {
        "id": ident,
        "name": labels.get(ident, meta["canonical_name"]),
        "canonical_name": meta["canonical_name"],
        "present_in_snapshot": ident in labels,
        "comparability": meta["comparability"],
        "note": meta["note"],
        "label_changed_at": changed_at,
        "first_snapshot_label": _label(dims, meta["first_snapshot_id"]),
        "last_snapshot_label": _label(dims, meta["last_snapshot_id"]),
        "kpis": {
            **{m: k[m] for m in ("registrations", "entities", "entities_unknown", "reach_municipalities", "reach_districts")},
            "share": share(k["registrations"], national),
            "municipalities_total": len(dims.municipalities),
            "districts_total": len(dims.districts),
        },
        "level": level,
        "regions": table["data"],
        "unknown_geography_records": table["unknown_geography_records"],
        "regions_without": [r for r in table["data"] if r["value"] == 0],
        "top_districts": top_groups(conn, revision_id, snap.snapshot_id, "district", sel, 10, dims.districts),
        "top_municipalities": top_groups(
            conn, revision_id, snap.snapshot_id, "municipality", sel, 10, {c: v[0] for c, v in dims.municipalities.items()}
        ),
        "history": region_series(conn, revision_id, dims, sel),
        "name_history": names,
    }
    fed_labels = snapshot_labels(conn, revision_id, snap.snapshot_id, "federation")
    if kind == "sport":
        related = top_groups(conn, revision_id, snap.snapshot_id, "federation", sel, None, fed_labels)
        present = {r["id"] for r in related}
        for fid, f in dims.federations.items():  # federations of the category that are not in this version
            if f["sport_id"] == ident and fid not in present:
                related.append({"id": fid, "name": f["canonical_name"], "registrations": 0, "entities": 0, "share": None})
        out["prefixes"] = [p for p in (meta["prefixes"] or "").split("|") if p]
        out["federations"] = related
    else:
        sport = dims.sports[meta["sport_id"]]
        sport_labels = snapshot_labels(conn, revision_id, snap.snapshot_id, "sport")
        out["prefix"] = ident
        out["sport"] = {
            "id": meta["sport_id"],
            "name": sport_labels.get(meta["sport_id"], sport["canonical_name"]),
            "comparability": sport["comparability"],
        }
        out["same_name_federations"] = [
            {
                "id": x,
                "name": dims.federations[x]["canonical_name"],
                "first_snapshot_label": _label(dims, dims.federations[x]["first_snapshot_id"]),
                "last_snapshot_label": _label(dims, dims.federations[x]["last_snapshot_id"]),
            }
            for x in (meta["same_name_federation_ids"] or "").split("|")
            if x and x in dims.federations
        ]
    return out


def _label(dims: Dimensions, snapshot_id: str | None) -> str | None:
    if not snapshot_id:
        return None
    return snapshot_id.split("_", 1)[1]


def dimension_options(conn: Connection, revision_id: str, dims: Dimensions, snap: Snapshot) -> dict[str, Any]:
    """Options for the filters, with the name written in the selected version and the canonical name."""
    s_labels = snapshot_labels(conn, revision_id, snap.snapshot_id, "sport")
    f_labels = snapshot_labels(conn, revision_id, snap.snapshot_id, "federation")
    sports = [
        {
            "id": i,
            "name": s_labels.get(i, m["canonical_name"]),
            "canonical_name": m["canonical_name"],
            "comparability": m["comparability"],
            "present": i in s_labels,
            "unknown": i == UNKNOWN_SPORT,
        }
        for i, m in dims.sports.items()
    ]
    feds = [
        {
            "id": i,
            "name": f_labels.get(i, m["canonical_name"]),
            "canonical_name": m["canonical_name"],
            "sport_id": m["sport_id"],
            "comparability": m["comparability"],
            "present": i in f_labels,
            "same_name_federation_ids": [x for x in (m["same_name_federation_ids"] or "").split("|") if x],
        }
        for i, m in dims.federations.items()
    ]
    sports.sort(key=lambda r: (r["name"].lower(), r["id"]))
    feds.sort(key=lambda r: (r["name"].lower(), r["id"]))
    return {
        "districts": sorted(({"code": c, "name": n} for c, n in dims.districts.items()), key=lambda r: (r["name"], r["code"])),
        "municipalities": sorted(
            ({"code": c, "name": n, "district_code": d} for c, (n, d) in dims.municipalities.items()),
            key=lambda r: (r["name"], r["code"]),
        ),
        "sports": sports,
        "federations": feds,
    }


__all__ = ["listing", "profile", "dimension_options", "LEVEL_COLUMN"]
