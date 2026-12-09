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


# ---------- helpers ----------

def _vid(vs, i) -> int:
    return vs[i].id


def _totals(conn, vid: int) -> sqlite3.Row:
    return conn.execute("SELECT * FROM version_totals WHERE version_id = ?", (vid,)).fetchone()


def sport_by_slug(conn, slug: str) -> sqlite3.Row:
    row = conn.execute("SELECT id, name, short_name, slug FROM sports WHERE slug = ?", (slug,)).fetchone()
    if row is None:
        raise ApiError(404, "unknown_sport")
    return row


def place_kind(conn, code: str) -> tuple[str, sqlite3.Row]:
    row = conn.execute("SELECT code, name, district_code FROM municipalities WHERE code = ?", (code,)).fetchone()
    if row is not None:
        return "municipality", row
    row = conn.execute("SELECT code, name FROM districts WHERE code = ?", (code,)).fetchone()
    if row is not None:
        return "district", row
    raise ApiError(404, "unknown_place")


def _series(conn, sql: str, args: tuple) -> list[dict]:
    """All versions in date order with a count (0 where the query has no row)."""
    counts = {r[0]: r[1] for r in conn.execute(sql, args)}
    return [{"label": r["label"], "clubs": counts.get(r["id"], 0)}
            for r in conn.execute("SELECT id, label FROM versions ORDER BY as_of")]


# ---------- endpoints ----------

def overview(conn, v, b) -> dict:
    vs, iv, ib = resolve(conn, v, b)
    tv, tb = _totals(conn, _vid(vs, iv)), _totals(conn, _vid(vs, ib))
    out = {"v": vs[iv].label, "b": vs[ib].label}
    for k in ("clubs", "sports", "federations", "municipalities_with_club"):
        out[k] = tv[k]
        out[k + "_b"] = tb[k]
    out["legal_entities"] = tv["legal_entities"]
    return out


def map_units(conn, v, b, level: str, sport: str | None) -> dict:
    if level not in ("m", "d"):
        raise ApiError(400, "bad_level")
    vs, iv, ib = resolve(conn, v, b)
    idv, idb = _vid(vs, iv), _vid(vs, ib)
    sp = sport_by_slug(conn, sport) if sport else None
    if level == "m":
        units = conn.execute("SELECT code, name, district_code AS district FROM municipalities ORDER BY code").fetchall()
        agg, key, agg_s = "agg_muni", "municipality_code", "agg_muni_sport"
    else:
        units = conn.execute("SELECT code, name, NULL AS district FROM districts ORDER BY code").fetchall()
        agg, key, agg_s = "agg_district", "district_code", "agg_district_sport"
    base = {r[key]: r for r in conn.execute(f"SELECT * FROM {agg} WHERE version_id = ?", (idv,))}
    base_b = {r[key]: r for r in conn.execute(f"SELECT * FROM {agg} WHERE version_id = ?", (idb,))}
    if sp:
        cur = {r[0]: r[1] for r in conn.execute(f"SELECT {key}, clubs FROM {agg_s} WHERE version_id = ? AND sport_id = ?", (idv, sp["id"]))}
        old = {r[0]: r[1] for r in conn.execute(f"SELECT {key}, clubs FROM {agg_s} WHERE version_id = ? AND sport_id = ?", (idb, sp["id"]))}
    out = []
    for u in units:
        c = u["code"]
        item = {"code": c, "name": u["name"], "district": u["district"]}
        if sp:
            item.update(clubs=cur.get(c, 0), clubs_b=old.get(c, 0), clubs_all=base[c]["clubs"] if c in base else 0)
        else:
            item.update(clubs=base[c]["clubs"] if c in base else 0, clubs_b=base_b[c]["clubs"] if c in base_b else 0,
                        sports=base[c]["sports"] if c in base else 0)
        out.append(item)
    return {"v": vs[iv].label, "b": vs[ib].label, "level": level, "sport": sp["slug"] if sp else None, "units": out}


def place(conn, code: str, v, b) -> dict:
    kind, row = place_kind(conn, code)
    vs, iv, ib = resolve(conn, v, b)
    idv, idb = _vid(vs, iv), _vid(vs, ib)
    if kind == "municipality":
        agg, key, agg_s = "agg_muni", "municipality_code", "agg_muni_sport"
        n_units = conn.execute("SELECT COUNT(*) FROM municipalities").fetchone()[0]
    else:
        agg, key, agg_s = "agg_district", "district_code", "agg_district_sport"
        n_units = conn.execute("SELECT COUNT(*) FROM districts").fetchone()[0]

    def one(vid, col="clubs", c=code, a=agg, k=key):
        r = conn.execute(f"SELECT {col} FROM {a} WHERE version_id = ? AND {k} = ?", (vid, c)).fetchone()
        return r[0] if r else 0

    clubs = one(idv)
    all_counts = [r[0] for r in conn.execute(f"SELECT clubs FROM {agg} WHERE version_id = ?", (idv,))]
    rank = 1 + sum(1 for x in all_counts if x > clubs)
    tv, tb = _totals(conn, idv), _totals(conn, idb)
    cur = {r[0]: r[1] for r in conn.execute(f"SELECT sport_id, clubs FROM {agg_s} WHERE version_id = ? AND {key} = ?", (idv, code))}
    old = {r[0]: r[1] for r in conn.execute(f"SELECT sport_id, clubs FROM {agg_s} WHERE version_id = ? AND {key} = ?", (idb, code))}
    sports = {r["id"]: r for r in conn.execute("SELECT id, slug FROM sports")}
    # ties: the sport with more clubs nationally first (the order of the design), then by slug
    nat_size = {r[0]: r[1] for r in conn.execute("SELECT sport_id, clubs FROM agg_national_sport WHERE version_id = ?", (idv,))}
    by_sport = [{"slug": sports[s]["slug"], "clubs": cur.get(s, 0), "clubs_b": old.get(s, 0), "_n": nat_size.get(s, 0)}
                for s in set(cur) | set(old)]
    by_sport.sort(key=lambda x: (-x["clubs"], -x["_n"], x["slug"]))
    for x in by_sport:
        del x["_n"]
    out = {
        "v": vs[iv].label, "b": vs[ib].label, "code": code, "name": row["name"], "kind": kind,
        "clubs": clubs, "clubs_b": one(idb), "sports": one(idv, "sports"), "sports_b": one(idb, "sports"),
        "rank": rank, "rank_of": n_units,
        "national": {"clubs": tv["clubs"], "clubs_b": tb["clubs"], "sports": tv["sports"]},
        "by_sport": by_sport,
        "series": _series(conn, f"SELECT version_id, clubs FROM {agg} WHERE {key} = ?", (code,)),
    }
    if kind == "municipality":
        d = row["district_code"]
        dname = conn.execute("SELECT name FROM districts WHERE code = ?", (d,)).fetchone()[0]
        out["district"] = {"code": d, "name": dname}
        out["district_totals"] = {"code": d, "name": dname,
                                  "clubs": one(idv, "clubs", d, "agg_district", "district_code"),
                                  "clubs_b": one(idb, "clubs", d, "agg_district", "district_code"),
                                  "sports": one(idv, "sports", d, "agg_district", "district_code")}
    else:
        out["municipalities_count"] = conn.execute("SELECT COUNT(*) FROM municipalities WHERE district_code = ?", (code,)).fetchone()[0]
    return out


def _clubs_where(conn, vid: int, place_code: str | None, sport: str | None, q: str | None, district: str | None):
    where, args = ["c.version_id = ?"], [vid]
    if place_code:
        kind, _ = place_kind(conn, place_code)
        where.append("c.municipality_code = ?" if kind == "municipality" else "c.district_code = ?")
        args.append(place_code)
    if district:
        place_kind(conn, district)
        where.append("c.district_code = ?")
        args.append(district)
    if sport:
        where.append("c.sport_id = ?")
        args.append(sport_by_slug(conn, sport)["id"])
    if q and q.strip():
        where.append("lower_bg(c.club_name) LIKE ? ESCAPE '\\'")
        args.append("%" + db.like_escape(q.strip().casefold()) + "%")
    return " AND ".join(where), args


CLUB_SELECT = """SELECT c.club_name AS name, s.name AS sport, f.name AS federation,
       COALESCE(st.kind || ' ' || st.name, c.seat_raw) AS settlement, m.name AS municipality,
       c.registration_date AS registration_date
  FROM club_rows c LEFT JOIN sports s ON s.id = c.sport_id LEFT JOIN federations f ON f.id = c.federation_id
  LEFT JOIN settlements st ON st.ekatte = c.settlement_ekatte LEFT JOIN municipalities m ON m.code = c.municipality_code"""


def clubs(conn, v, place_code=None, sport=None, q=None, district=None, offset=0, limit=50, paged=True) -> dict:
    vs, iv, _ = resolve(conn, v, None)
    where, args = _clubs_where(conn, _vid(vs, iv), place_code, sport, q, district)
    total = conn.execute(f"SELECT COUNT(*) FROM club_rows c WHERE {where}", args).fetchone()[0]
    sql = f"{CLUB_SELECT} WHERE {where} ORDER BY c.club_name COLLATE bg, c.row_no"
    if paged:
        sql += " LIMIT ? OFFSET ?"
        args = args + [limit, offset]
    items = [{"name": r["name"], "sport": r["sport"], "federation": r["federation"], "settlement": r["settlement"],
              "municipality": r["municipality"],
              "registration_month": (r["registration_date"][5:7] + "." + r["registration_date"][:4]) if r["registration_date"] else None,
              "registration_date": r["registration_date"]}
             for r in conn.execute(sql, args)]
    return {"v": vs[iv].label, "total": total, "items": items}


def sports_list(conn, v, b, kind: str) -> dict:
    if kind not in ("sports", "federations"):
        raise ApiError(400, "bad_kind")
    vs, iv, ib = resolve(conn, v, b)
    idv, idb = _vid(vs, iv), _vid(vs, ib)
    if kind == "sports":
        rows = conn.execute(
            """SELECT s.slug, s.name, s.short_name, a.clubs AS c, a.municipalities_with_club AS m,
                      ab.clubs AS cb, ab.municipalities_with_club AS mb
               FROM sports s LEFT JOIN agg_national_sport a ON a.sport_id = s.id AND a.version_id = ?
               LEFT JOIN agg_national_sport ab ON ab.sport_id = s.id AND ab.version_id = ?
               WHERE a.clubs IS NOT NULL OR ab.clubs IS NOT NULL""", (idv, idb)).fetchall()
    else:
        rows = conn.execute(
            """SELECT f.slug, f.name, f.short_name, a.clubs AS c, NULL AS m, ab.clubs AS cb, NULL AS mb
               FROM federations f LEFT JOIN agg_federation a ON a.federation_id = f.id AND a.version_id = ?
               LEFT JOIN agg_federation ab ON ab.federation_id = f.id AND ab.version_id = ?
               WHERE a.clubs IS NOT NULL OR ab.clubs IS NOT NULL""", (idv, idb)).fetchall()
    items = [{"slug": r["slug"], "name": r["name"], "short": r["short_name"], "clubs": r["c"] or 0, "clubs_b": r["cb"] or 0,
              "municipalities_with_club": (r["m"] or 0) if kind == "sports" else None,
              "municipalities_with_club_b": (r["mb"] or 0) if kind == "sports" else None} for r in rows]
    items.sort(key=lambda x: (-x["clubs"], db.bg_key(x["name"])))
    return {"v": vs[iv].label, "b": vs[ib].label, "kind": kind, "items": items}


def heatmap(conn, v) -> dict:
    vs, iv, _ = resolve(conn, v, None)
    idv = _vid(vs, iv)
    top = conn.execute("""SELECT s.id, s.slug, s.name, s.short_name FROM agg_national_sport a JOIN sports s ON s.id = a.sport_id
                          WHERE a.version_id = ? ORDER BY a.clubs DESC, s.name COLLATE bg LIMIT 12""", (idv,)).fetchall()
    cells = {(r[0], r[1]): r[2] for r in conn.execute(
        "SELECT district_code, sport_id, clubs FROM agg_district_sport WHERE version_id = ?", (idv,))}
    totals = {r[0]: r[1] for r in conn.execute("SELECT district_code, clubs FROM agg_district WHERE version_id = ?", (idv,))}
    rows = [{"district": d["code"], "name": d["name"], "clubs": totals.get(d["code"], 0),
             "values": [cells.get((d["code"], s["id"]), 0) for s in top]}
            for d in conn.execute("SELECT code, name FROM districts")]
    rows.sort(key=lambda r: (-r["clubs"], db.bg_key(r["name"])))
    return {"v": vs[iv].label, "sports": [s["slug"] for s in top],
            "sport_names": [{"slug": s["slug"], "name": s["name"], "short": s["short_name"]} for s in top], "rows": rows}


def sport(conn, slug: str, v, b) -> dict:
    sp = sport_by_slug(conn, slug)
    vs, iv, ib = resolve(conn, v, b)
    idv, idb = _vid(vs, iv), _vid(vs, ib)

    def nat(vid):
        r = conn.execute("SELECT clubs, municipalities_with_club FROM agg_national_sport WHERE version_id = ? AND sport_id = ?",
                         (vid, sp["id"])).fetchone()
        return (r[0], r[1]) if r else (0, 0)

    def per(table, key, vid):
        return {r[0]: r[1] for r in conn.execute(f"SELECT {key}, clubs FROM {table} WHERE version_id = ? AND sport_id = ?", (vid, sp["id"]))}

    (cv, mv), (cb, mb) = nat(idv), nat(idb)
    mcur, mold = per("agg_muni_sport", "municipality_code", idv), per("agg_muni_sport", "municipality_code", idb)
    dcur, dold = per("agg_district_sport", "district_code", idv), per("agg_district_sport", "district_code", idb)
    feds = [{"name": r[0], "clubs": r[1]} for r in conn.execute(
        """SELECT f.name, COUNT(*) AS n FROM club_rows c JOIN federations f ON f.id = c.federation_id
           WHERE c.version_id = ? AND c.sport_id = ? GROUP BY f.id ORDER BY n DESC, f.name COLLATE bg""", (idv, sp["id"]))]
    total = _totals(conn, idv)["clubs"]
    return {
        "v": vs[iv].label, "b": vs[ib].label, "slug": sp["slug"], "name": sp["name"], "short": sp["short_name"],
        "federations": feds, "clubs": cv, "clubs_b": cb, "municipalities_with_club": mv, "municipalities_with_club_b": mb,
        "districts_with_club": len(dcur), "districts_with_club_b": len(dold),
        "share": (cv / total) if total else 0.0,
        "by_municipality": [{"code": c, "clubs": mcur.get(c, 0), "clubs_b": mold.get(c, 0)} for c in sorted(set(mcur) | set(mold))],
        "by_district": [{"code": c, "clubs": dcur.get(c, 0), "clubs_b": dold.get(c, 0)} for c in sorted(set(dcur) | set(dold))],
        "series": _series(conn, "SELECT version_id, clubs FROM agg_national_sport WHERE sport_id = ?", (sp["id"],)),
    }


def trends(conn, v, b) -> dict:
    vs, iv, ib = resolve(conn, v, b)
    rows = conn.execute("""SELECT v.label, v.as_of, t.clubs, t.added, t.removed FROM versions v
                           JOIN version_totals t ON t.version_id = v.id ORDER BY v.as_of""").fetchall()
    series = [{"label": r["label"], "as_of": r["as_of"], "clubs": r["clubs"], "added": r["added"], "removed": r["removed"]} for r in rows]
    window = {"added": sum(s["added"] or 0 for s in series[ib + 1: iv + 1]),
              "removed": sum(s["removed"] or 0 for s in series[ib + 1: iv + 1])}
    return {"v": vs[iv].label, "b": vs[ib].label, "series": series, "window": window}


def deletions(conn, v, by: str) -> dict:
    from sportatlas.reasons import REASON_BG

    if by not in ("sport", "reason"):
        raise ApiError(400, "bad_by")
    vs, iv, _ = resolve(conn, v, None)
    ver = vs[iv]
    if by == "sport":
        recs = conn.execute("""SELECT substr(d.deletion_date, 1, 4) AS y, COALESCE(s.name, d.sport_raw) AS k,
                                      COALESCE(s.short_name, d.sport_raw) AS label, d.deletion_date
                               FROM deletion_records d LEFT JOIN sports s ON s.id = d.sport_id
                               WHERE d.deletion_date IS NOT NULL""").fetchall()
    else:
        recs = conn.execute("""SELECT substr(deletion_date, 1, 4) AS y, reason_category AS k, reason_category AS label, deletion_date
                               FROM deletion_records WHERE deletion_date IS NOT NULL""").fetchall()
    totals: dict[str, int] = {}
    labels: dict[str, str] = {}
    for r in recs:
        totals[r["k"]] = totals.get(r["k"], 0) + 1
        labels[r["k"]] = REASON_BG.get(r["label"], r["label"]) if by == "reason" else r["label"]
    # ties: the sport with more clubs in the latest version first (stable keys and colours for every v)
    size = {}
    if by == "sport":
        latest = conn.execute("SELECT MAX(id) FROM versions").fetchone()[0]
        size = {r[0]: r[1] for r in conn.execute(
            """SELECT s.name, a.clubs FROM agg_national_sport a JOIN sports s ON s.id = a.sport_id WHERE a.version_id = ?""", (latest,))}
    keys = [k for k, _ in sorted(totals.items(), key=lambda kv: (-kv[1], -size.get(kv[0], 0), kv[0]))[:4]]
    years: dict[int, list[int]] = {}
    limit = ver.as_of.isoformat()
    for r in recs:
        if r["deletion_date"] > limit:
            continue
        vals = years.setdefault(int(r["y"]), [0] * (len(keys) + 1))
        j = keys.index(r["k"]) if r["k"] in keys else len(keys)
        vals[j] += 1
    has_other = len(totals) > len(keys)
    out_years = []
    for y in sorted(years):
        vals = years[y]
        item = {"year": y, "total": sum(vals), "values": vals if has_other else vals[:-1]}
        if y == ver.as_of.year and not (ver.as_of.month == 12 and ver.as_of.day == 31):
            item["partial_until"] = ver.label
        out_years.append(item)
    key_list = [{"key": k, "label": labels[k], "name": k if by == "sport" else labels[k]} for k in keys]
    if has_other:
        key_list.append({"key": "other", "label": "други", "name": "други"})
    without = conn.execute("SELECT value FROM meta WHERE key = 'deletions_without_date'").fetchone()
    return {"v": ver.label, "by": by, "keys": key_list, "years": out_years,
            "without_date": int(without[0]) if without else 0}
