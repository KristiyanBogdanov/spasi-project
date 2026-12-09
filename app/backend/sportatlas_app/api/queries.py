"""SQL queries behind the API. Every value comes from the live database; nothing is invented here."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from .. import db, metrics
from .errors import ApiError


@dataclass(frozen=True)
class Version:
    id: int
    label: str
    precision: str
    as_of: date

    @property
    def display(self) -> str:
        return metrics.version_display(self.label)


def build_id(conn: sqlite3.Connection) -> str:
    row = conn.execute("SELECT value FROM meta WHERE key = 'build_id'").fetchone()
    return row["value"] if row else "none"


def versions(conn: sqlite3.Connection) -> list[Version]:
    return [Version(r["id"], r["label"], r["precision"], date.fromisoformat(r["as_of"]))
            for r in conn.execute("SELECT id, label, precision, as_of FROM versions ORDER BY as_of, id")]


def resolve(conn: sqlite3.Connection, v: str | None, b: str | None = None, need_b: bool = False):
    """Resolve the version labels v and b (spec §9.1). Returns (versions, iv, ib)."""
    vs = versions(conn)
    if not vs:
        raise ApiError(503, "not_ready")
    labels = [x.label for x in vs]
    if v is None or v == "":
        iv = len(vs) - 1
    elif v in labels:
        iv = labels.index(v)
    else:
        raise ApiError(404, "unknown_version")
    if b is None or b == "":
        ib = metrics.default_base_index([x.as_of for x in vs], iv)
    elif b in labels:
        ib = labels.index(b)
        if ib >= iv and not (iv == 0 and ib == 0):
            raise ApiError(400, "base_not_older")
    else:
        raise ApiError(404, "unknown_version")
    return vs, iv, ib


def meta(conn: sqlite3.Connection) -> dict:
    vs = versions(conn)
    as_ofs = [x.as_of for x in vs]
    m = db.get_meta(conn)
    latest_id = vs[-1].id if vs else -1
    sports = [dict(slug=r["slug"], name=r["name"], short=r["short_name"]) for r in conn.execute(
        """SELECT s.slug, s.name, s.short_name, COALESCE(a.clubs, 0) AS n FROM sports s
           LEFT JOIN agg_national_sport a ON a.sport_id = s.id AND a.version_id = ?
           ORDER BY n DESC, s.name COLLATE bg""", (latest_id,))]
    feds = [dict(slug=r["slug"], name=r["name"], short=r["short_name"]) for r in conn.execute(
        """SELECT f.slug, f.name, f.short_name, COALESCE(a.clubs, 0) AS n FROM federations f
           LEFT JOIN agg_federation a ON a.federation_id = f.id AND a.version_id = ?
           ORDER BY n DESC, f.name COLLATE bg""", (latest_id,))]
    return {
        "versions": [{"label": x.label, "display": x.display, "as_of": x.as_of.isoformat(), "precision": x.precision}
                     for x in vs],
        "default_v": vs[-1].label if vs else None,
        "default_b_for": {x.label: vs[metrics.default_base_index(as_ofs, i)].label for i, x in enumerate(vs)},
        "districts": [dict(code=r["code"], name=r["name"]) for r in
                      conn.execute("SELECT code, name FROM districts ORDER BY name COLLATE bg")],
        "municipalities": [dict(code=r["code"], name=r["name"], district=r["district_code"]) for r in
                           conn.execute("SELECT code, name, district_code FROM municipalities ORDER BY name COLLATE bg")],
        "sports": sports,
        "federations": feds,
        "sources": {
            "terms_of_use_name": m.get("terms_of_use_name"),
            "ekatte_as_of": m.get("ekatte_as_of"),
            "boundaries_version": m.get("boundaries_version"),
            "boundaries_as_of": m.get("boundaries_as_of"),
            "last_checked_at": m.get("last_checked_at"),
        },
    }
