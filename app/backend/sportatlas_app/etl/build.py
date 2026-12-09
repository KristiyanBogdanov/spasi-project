"""Build a new SQLite file from allowlisted rows (spec §4).

Input: every main version and deletion list as allowlisted rows (from the live database and/or newly accepted
payloads) plus the NSI reference. Output: a complete database file; the caller swaps it in atomically.
"""
from __future__ import annotations

import os
import secrets
import sqlite3
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import pandas as pd
from sportatlas.geo import match_location, match_seat_only
from sportatlas.identity import (build_registration_history, deletion_date_quality, is_placeholder_regno,
                                 match_deletion_records, name_key)
from sportatlas.labels import label_mapping
from sportatlas.profiling import period_bounds

from .. import db, logs
from ..metrics import flows
from . import names, privacy
from .parse import DELETION_COLUMNS, MAIN_COLUMNS
from .reference import EXPECTED_DISTRICTS, EXPECTED_MUNICIPALITIES, Reference

log = logs.get("build")


class BuildError(Exception):
    """A build check failed; the live database is kept."""

    def __init__(self, reason_code: str, message: str):
        super().__init__(message)
        self.reason_code = reason_code


@dataclass
class MainVersion:
    label: str
    precision: str
    as_of: date
    resource_id: str
    sha256: str
    retrieved_at: str
    legal_entities: int
    rows: pd.DataFrame  # parse.MAIN_COLUMNS


@dataclass
class DeletionList:
    label: str
    as_of: date
    resource_id: str
    sha256: str
    retrieved_at: str
    rows: pd.DataFrame  # parse.DELETION_COLUMNS


@dataclass
class BuildInput:
    mains: list[MainVersion]
    deletions: list[DeletionList]
    reference: Reference
    meta: dict = field(default_factory=dict)  # terms_of_use_name, dataset_uri, last_checked_at, last_published_at
    sync_state: list[dict] = field(default_factory=list)
    sync_runs: list[dict] = field(default_factory=list)
    expected_counts: tuple[int, int] = (EXPECTED_MUNICIPALITIES, EXPECTED_DISTRICTS)


@dataclass
class BuildReport:
    build_id: str
    versions: int
    deletion_lists: int
    club_rows: int
    deletion_records: int
    excluded: list[str] = field(default_factory=list)


def _utc_now() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------- preparation ----------

def _check_drop(mains: list[MainVersion]) -> tuple[list[MainVersion], list[str]]:
    """The newest main version must not lose more than 50 % of rows (spec §4.7); otherwise it is excluded."""
    mains = sorted(mains, key=lambda m: (m.as_of, m.label))
    excluded = []
    if len(mains) >= 2 and len(mains[-1].rows) < 0.5 * len(mains[-2].rows):
        bad = mains.pop()
        excluded.append(bad.resource_id)
        log.warning("[build] excluded resource %s (main %s): %d rows after %d", bad.resource_id, bad.label,
                    len(bad.rows), len(mains[-1].rows))
    return mains, excluded


def _canonical_labels(active: pd.DataFrame, mains: list[MainVersion]):
    labels = pd.Series([m.label for m in mains])
    seq = pd.Series(range(len(mains)), index=[f"A_{m.label}" for m in mains])
    df = active.rename(columns={"sport_raw": "sport", "federation_raw": "federation_name"})
    sport_map = label_mapping(df, "sport", seq, labels, "sport")
    fed_map = label_mapping(df, "federation_name", seq, labels, "federation")
    s_lookup = {(r.prefix, r.raw_value): r.canonical_value for r in sport_map.itertuples()}
    f_lookup = {(r.prefix, r.raw_value): r.canonical_value for r in fed_map.itertuples()}
    sport_c = [s_lookup.get((p, s), s) for p, s in zip(active["prefix"], active["sport_raw"])]
    fed_c = [f_lookup.get((p, f), f) for p, f in zip(active["prefix"], active["federation_raw"])]
    raw_to_canon = sport_map[sport_map["raw_value"] != ""].groupby("raw_value")["canonical_value"].agg(lambda s: sorted(set(s)))
    raw_to_canon = raw_to_canon[raw_to_canon.map(len) == 1].map(lambda v: v[0])
    return sport_c, fed_c, raw_to_canon


def _geography(active: pd.DataFrame, ref: Reference) -> pd.DataFrame:
    triples = active[["seat_raw", "municipality_raw", "district_raw"]].drop_duplicates().reset_index(drop=True)
    matched = pd.DataFrame([match_location(ref.ekatte, *t) for t in triples.itertuples(index=False)])
    geo = pd.concat([triples, matched[["settlement_ekatte", "municipality_code", "district_code", "geo_level"]]], axis=1)
    return active.merge(geo, on=["seat_raw", "municipality_raw", "district_raw"], how="left")


def _deletion_records(deletions: list[DeletionList], active: pd.DataFrame, mains: list[MainVersion],
                      raw_to_canon: pd.Series, ref: Reference) -> pd.DataFrame:
    """Deduplicate deletion lists into records (logic of data-analysis/scripts/normalize.py)."""
    cols = ["registration_no", "club_name", "deletion_date", "reason_category", "sport_raw", "sport_canonical",
            "seat_raw", "municipality_code", "district_code", "first_list_label", "last_list_label"]
    if not deletions:
        return pd.DataFrame(columns=cols)
    deletions = sorted(deletions, key=lambda d: (d.as_of, d.label))
    frames = []
    for k, d in enumerate(deletions):
        f = d.rows.copy()
        f["snapshot_id"] = f"D_{d.label}"
        f["dseq"] = k
        frames.append(f)
    deleted = pd.concat(frames, ignore_index=True)
    deleted["deletion_date"] = deleted["stated_deletion_date"]
    deleted["sport_canonical"] = deleted["sport_raw"].map(raw_to_canon).fillna(deleted["sport_raw"])
    deleted["name_key"] = deleted["club_name"].map(name_key)
    deleted["rec_key"] = deleted["registration_no"] + "|" + deleted["deletion_date"].fillna("") + "|" + deleted["name_key"]
    deleted["dup_rank"] = deleted.groupby(["snapshot_id", "rec_key"]).cumcount()
    deleted["rec_key"] = deleted["rec_key"] + "|" + deleted["dup_rank"].astype(str)
    recs = (deleted.sort_values("dseq", kind="stable").groupby("rec_key").agg(
        registration_no=("registration_no", "first"), deletion_date=("deletion_date", "first"),
        club_name=("club_name", "last"), seat=("seat_raw", "last"), sport=("sport_raw", "last"),
        sport_canonical=("sport_canonical", "last"), reason_category=("reason_category", "last"),
        first_seen=("snapshot_id", "first"), last_seen=("snapshot_id", "last"),
        n_snapshots=("snapshot_id", "nunique"), first_dseq=("dseq", "min"), last_dseq=("dseq", "max")).reset_index())
    recs = recs.sort_values(["deletion_date", "registration_no", "rec_key"]).reset_index(drop=True)
    recs["deletion_record_id"] = [f"DR{n:05d}" for n in range(1, len(recs) + 1)]
    recs["prefix"] = recs["registration_no"].str[:3]
    recs["placeholder_regno"] = recs["registration_no"].map(is_placeholder_regno)
    recs["in_latest_list"] = recs["last_dseq"] == len(deletions) - 1

    # snapshot table in the shape the identity rules expect
    snap_rows = []
    for k, m in enumerate(mains):
        s, e = period_bounds(m.label, m.precision)
        snap_rows.append({"snapshot_id": f"A_{m.label}", "seq": k, "period_start": s.isoformat(), "period_end": e.isoformat()})
    for d in deletions:
        prec = "month" if len(d.label) == 7 else "day"
        s, e = period_bounds(d.label, prec)
        snap_rows.append({"snapshot_id": f"D_{d.label}", "seq": None, "period_start": s.isoformat(), "period_end": e.isoformat()})
    snaps = pd.DataFrame(snap_rows)
    pend = snaps.set_index("snapshot_id")["period_end"]
    recs["first_seen_period_end"] = recs["first_seen"].map(pend)
    recs["last_seen_period_end"] = recs["last_seen"].map(pend)

    act = active.rename(columns={"seat_raw": "seat"}).copy()
    act["legal_entity_id"] = None
    hist = build_registration_history(act, snaps)
    match = match_deletion_records(recs, hist, act, snaps)
    recs = recs.merge(match, on="deletion_record_id")
    recs["deletion_date_quality"] = deletion_date_quality(recs)

    seq = {f"A_{m.label}": k for k, m in enumerate(mains)}
    last_geo = (act[act["regno_valid"]].assign(seq=act["snapshot_id"].map(seq)).sort_values("seq", kind="stable")
                .groupby("registration_no")[["municipality_code", "district_code"]].last())
    muni, dist = [], []
    for r in recs.itertuples(index=False):
        if r.match_status in ("confirmed", "probable") and r.matched_registration_no in last_geo.index:
            g = last_geo.loc[r.matched_registration_no]
            muni.append(g["municipality_code"])
            dist.append(g["district_code"])
        else:
            g = match_seat_only(ref.ekatte, r.seat)
            muni.append(g["municipality_code"])
            dist.append(g["district_code"])
    sport_by_record = _deletion_sports(recs, act, mains)
    out = pd.DataFrame({
        "registration_no": recs["registration_no"], "club_name": recs["club_name"],
        "deletion_date": recs["deletion_date"].where(recs["deletion_date_quality"] == "ok"),
        "reason_category": recs["reason_category"], "sport_raw": recs["sport"], "sport_canonical": sport_by_record,
        "seat_raw": recs["seat"], "municipality_code": muni, "district_code": dist,
        "first_list_label": recs["first_seen"].str[2:], "last_list_label": recs["last_seen"].str[2:],
    })
    return out[cols]


def _deletion_sports(recs: pd.DataFrame, act: pd.DataFrame, mains: list[MainVersion]) -> list[str]:
    """Sport of each deletion record by registration number, not by label (FIX_SPEC_1 B2):

    1. the exact registration number occurs in a main list -> the canonical sport of its latest main-list row;
    2. otherwise its prefix (the part before "-", also for placeholders like "193-000") occurs in a main list ->
       the prefix's canonical sport (the sport of the prefix's rows in the latest version where it occurs);
    3. otherwise the raw label mapped through the main-list labels (``sport_canonical`` of the record).
    """
    seq = {f"A_{m.label}": k for k, m in enumerate(mains)}
    rows = act.assign(seq=act["snapshot_id"].map(seq))
    numbered = rows[rows["registration_no"] != ""].sort_values("seq", kind="stable")
    by_number = numbered.groupby("registration_no")["sport_canonical"].last()
    valid = rows[rows["regno_valid"] & (rows["sport_canonical"] != "")]
    latest = valid[valid["seq"] == valid.groupby("prefix")["seq"].transform("max")]
    by_prefix = latest.groupby("prefix")["sport_canonical"].agg(lambda x: x.value_counts().index[0])
    out = []
    for regno, label_sport in zip(recs["registration_no"], recs["sport_canonical"]):
        sport = by_number.get(regno) if regno else None
        if not sport:
            prefix = regno.split("-")[0] if "-" in (regno or "") else ""
            sport = by_prefix.get(prefix) if prefix else None
        out.append(sport or label_sport)
    return out


# ---------- writing ----------

def _none(v):
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    return v


def _rows(df: pd.DataFrame, columns: list[str]):
    for rec in df[columns].itertuples(index=False, name=None):
        yield tuple(_none(x) for x in rec)


AGGREGATES = [
    """INSERT INTO agg_muni SELECT version_id, municipality_code, COUNT(*), COUNT(DISTINCT sport_id)
       FROM club_rows WHERE municipality_code IS NOT NULL GROUP BY version_id, municipality_code""",
    """INSERT INTO agg_district SELECT version_id, district_code, COUNT(*), COUNT(DISTINCT sport_id), COUNT(DISTINCT municipality_code)
       FROM club_rows WHERE district_code IS NOT NULL GROUP BY version_id, district_code""",
    """INSERT INTO agg_muni_sport SELECT version_id, municipality_code, sport_id, COUNT(*)
       FROM club_rows WHERE municipality_code IS NOT NULL AND sport_id IS NOT NULL GROUP BY version_id, municipality_code, sport_id""",
    """INSERT INTO agg_district_sport SELECT version_id, district_code, sport_id, COUNT(*)
       FROM club_rows WHERE district_code IS NOT NULL AND sport_id IS NOT NULL GROUP BY version_id, district_code, sport_id""",
    """INSERT INTO agg_national_sport SELECT version_id, sport_id, COUNT(*), COUNT(DISTINCT municipality_code)
       FROM club_rows WHERE sport_id IS NOT NULL GROUP BY version_id, sport_id""",
    """INSERT INTO agg_federation SELECT version_id, federation_id, COUNT(*)
       FROM club_rows WHERE federation_id IS NOT NULL GROUP BY version_id, federation_id""",
]


def build_database(inp: BuildInput, out_path: Path, progress=None) -> BuildReport:
    """Write a complete database to ``out_path`` (removed on failure). Raises BuildError if a check fails."""
    if out_path.exists():
        out_path.unlink()
    try:
        return _build(inp, out_path, progress)
    except BaseException:
        if out_path.exists():
            out_path.unlink()
        raise


def _build(inp: BuildInput, out_path: Path, progress) -> BuildReport:
    step = progress or (lambda *_: None)
    ref = inp.reference
    mains, excluded = _check_drop(inp.mains)
    if not mains:
        raise BuildError("no_main_version", "no accepted main version")
    as_ofs = [m.as_of for m in mains]
    if any(b <= a for a, b in zip(as_ofs, as_ofs[1:])):
        raise BuildError("versions_not_ordered", "main versions are not strictly ordered by date")
    step("build", 1, 6)

    frames = []
    for k, m in enumerate(mains):
        f = m.rows[MAIN_COLUMNS].copy()
        f["version_id"] = k
        f["snapshot_id"] = f"A_{m.label}"
        frames.append(f)
    active = pd.concat(frames, ignore_index=True)
    sport_c, fed_c, raw_to_canon = _canonical_labels(active, mains)
    active["sport_canonical"] = sport_c
    active["federation_canonical"] = fed_c
    active = _geography(active, ref)
    step("build", 2, 6)

    records = _deletion_records(inp.deletions, active, mains, raw_to_canon, ref)
    step("build", 3, 6)

    sport_names = sorted({s for s in active["sport_canonical"] if s} | {s for s in records["sport_canonical"] if s})
    fed_names = sorted({f for f in active["federation_canonical"] if f})
    s_slug, f_slug = names.unique_slugs(sport_names), names.unique_slugs(fed_names)
    sport_id = {n: i + 1 for i, n in enumerate(sport_names)}
    fed_id = {n: i + 1 for i, n in enumerate(fed_names)}
    active["sport_id"] = active["sport_canonical"].map(sport_id)
    active["federation_id"] = active["federation_canonical"].map(fed_id)
    records["sport_id"] = records["sport_canonical"].map(sport_id)

    # flows over valid registration numbers (spec §8.2)
    regsets = [set(active.loc[(active["version_id"] == k) & active["regno_valid"], "registration_no"]) for k in range(len(mains))]
    flow = [flows(regsets[k - 1] if k else None, regsets[k]) for k in range(len(mains))]
    for k in range(1, len(mains)):
        added, removed = flow[k]
        if len(regsets[k]) != len(regsets[k - 1]) + added - removed:
            raise BuildError("balance_failed", f"balance check failed at {mains[k].label}")

    conn = db.connect_rw(out_path)
    try:
        conn.execute("PRAGMA journal_mode = OFF")
        conn.execute("PRAGMA synchronous = OFF")
        db.create_schema(conn)
        ek = ref.ekatte
        conn.executemany("INSERT INTO districts VALUES (?, ?)", ek.districts[["district_code", "name"]].itertuples(index=False, name=None))
        conn.executemany("INSERT INTO municipalities VALUES (?, ?, ?)",
                         ek.municipalities[["municipality_code", "name", "district_code"]].itertuples(index=False, name=None))
        sett = ek.settlements[~ek.settlements["historical_name"]].drop_duplicates("ekatte")
        conn.executemany("INSERT INTO settlements VALUES (?, ?, ?, ?)",
                         sett[["ekatte", "name", "type", "municipality_code"]].itertuples(index=False, name=None))
        conn.executemany("INSERT INTO versions VALUES (?,?,?,?,?,?,?,?)",
                         [(k, m.label, m.precision, m.as_of.isoformat(), m.resource_id, m.sha256, m.retrieved_at,
                           m.legal_entities) for k, m in enumerate(mains)])
        conn.executemany("INSERT INTO sports VALUES (?,?,?,?)",
                         [(sport_id[n], n, names.sport_short(n), s_slug[n]) for n in sport_names])
        conn.executemany("INSERT INTO federations VALUES (?,?,?,?)",
                         [(fed_id[n], n, names.federation_short(n), f_slug[n]) for n in fed_names])
        active["regno_valid_i"] = active["regno_valid"].astype(int)
        active["registration_no_db"] = active["registration_no"].where(active["registration_no"] != "")
        conn.executemany(
            "INSERT INTO club_rows VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            _rows(active, ["version_id", "row_no", "registration_no_db", "regno_valid_i", "prefix", "club_name", "sport_raw",
                           "sport_id", "federation_raw", "federation_id", "seat_raw", "municipality_raw", "district_raw",
                           "settlement_ekatte", "municipality_code", "district_code", "geo_level", "registration_date"]))
        step("build", 4, 6)
        for d in sorted(inp.deletions, key=lambda d: (d.as_of, d.label)):
            conn.execute("INSERT INTO deletion_lists VALUES (?,?,?,?,?,?)",
                         (d.label, d.as_of.isoformat(), d.resource_id, d.sha256, d.retrieved_at, len(d.rows)))
            f = d.rows[DELETION_COLUMNS].copy()
            f["list_label"] = d.label
            conn.executemany("INSERT INTO deletion_rows VALUES (?,?,?,?,?,?,?,?)",
                             _rows(f, ["list_label", "row_no", "registration_no", "club_name", "stated_deletion_date",
                                       "reason_category", "sport_raw", "seat_raw"]))
        records = records.reset_index(drop=True)
        records["id"] = range(1, len(records) + 1)
        conn.executemany("INSERT INTO deletion_records VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                         _rows(records, ["id", "registration_no", "club_name", "deletion_date", "reason_category", "sport_raw",
                                         "sport_id", "seat_raw", "municipality_code", "district_code", "first_list_label",
                                         "last_list_label"]))
        for sql in AGGREGATES:
            conn.execute(sql)
        conn.executemany(
            """INSERT INTO version_totals SELECT v.id, COUNT(c.row_no), COUNT(DISTINCT c.sport_id), COUNT(DISTINCT c.federation_id),
                   COUNT(DISTINCT c.municipality_code), v.legal_entities, ?, ?
               FROM versions v LEFT JOIN club_rows c ON c.version_id = v.id WHERE v.id = ? GROUP BY v.id""",
            [(flow[k][0], flow[k][1], k) for k in range(len(mains))])
        step("build", 5, 6)
        built_at = _utc_now()
        build_id = built_at + "-" + secrets.token_hex(3)
        meta = {
            "build_id": build_id, "built_at": built_at, "schema_version": db.SCHEMA_VERSION,
            "ekatte_as_of": ref.ekatte_as_of, "boundaries_version": ref.boundaries_version,
            "boundaries_as_of": ref.boundaries_as_of,
            "deletions_without_date": int(records["deletion_date"].isna().sum()),
        }
        for k in ("terms_of_use_name", "dataset_uri", "last_checked_at", "last_published_at"):
            if inp.meta.get(k):
                meta[k] = inp.meta[k]
        meta.setdefault("terms_of_use_name", "")
        meta.setdefault("dataset_uri", "")
        for k, v in meta.items():
            db.set_meta(conn, k, v)
        for s in inp.sync_state:
            conn.execute("""INSERT INTO sync_state(resource_id, kind, label, sha256, retrieved_at, status, uri, remote_updated_at,
                            remote_version, n_rows) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                         (s["resource_id"], s["kind"], s.get("label"), s.get("sha256") or "", s.get("retrieved_at") or "",
                          s["status"], s.get("uri"), s.get("remote_updated_at"), s.get("remote_version"), s.get("n_rows")))
        for r in inp.sync_runs:
            conn.execute("""INSERT INTO sync_runs(id, started_at, finished_at, status, checked, downloaded, accepted, quarantined,
                            published, reason_code, message) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                         (r["id"], r["started_at"], r.get("finished_at"), r["status"], r.get("checked"), r.get("downloaded"),
                          r.get("accepted"), r.get("quarantined"), r.get("published", 0), r.get("reason_code"), r.get("message")))
        conn.commit()
        run_checks(conn, inp.expected_counts)
        conn.close()
        conn = None
        _fsync(out_path)
    finally:
        if conn is not None:
            conn.close()
    step("build", 6, 6)
    report = BuildReport(build_id, len(mains), len(inp.deletions), len(active), len(records), excluded)
    log.info("[build] %d main versions, %d deletion lists, %d club rows; checks ok", report.versions,
             report.deletion_lists, report.club_rows)
    return report


def _fsync(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def run_checks(conn: sqlite3.Connection, expected_counts=(EXPECTED_MUNICIPALITIES, EXPECTED_DISTRICTS)) -> None:
    n_m, n_d = expected_counts
    one = lambda sql, *a: conn.execute(sql, a).fetchone()[0]  # noqa: E731
    if one("SELECT COUNT(*) FROM districts") != n_d or one("SELECT COUNT(*) FROM municipalities") != n_m:
        raise BuildError("reference_counts", "district/municipality reference counts differ from the expected")
    if one("SELECT COUNT(*) FROM club_rows c WHERE c.municipality_code IS NOT NULL AND NOT EXISTS "
           "(SELECT 1 FROM municipalities m WHERE m.code = c.municipality_code)"):
        raise BuildError("unknown_municipality", "club rows reference unknown municipalities")
    latest = one("SELECT MAX(id) FROM versions")
    clubs = one("SELECT clubs FROM version_totals WHERE version_id = ?", latest)
    checks = {
        "rows": one("SELECT COUNT(*) FROM club_rows WHERE version_id = ?", latest),
        "muni": one("SELECT COALESCE(SUM(clubs),0) FROM agg_muni WHERE version_id = ?", latest)
        + one("SELECT COUNT(*) FROM club_rows WHERE version_id = ? AND municipality_code IS NULL", latest),
        "district": one("SELECT COALESCE(SUM(clubs),0) FROM agg_district WHERE version_id = ?", latest)
        + one("SELECT COUNT(*) FROM club_rows WHERE version_id = ? AND district_code IS NULL", latest),
        "sport": one("SELECT COALESCE(SUM(clubs),0) FROM agg_national_sport WHERE version_id = ?", latest)
        + one("SELECT COUNT(*) FROM club_rows WHERE version_id = ? AND sport_id IS NULL", latest),
        "federation": one("SELECT COALESCE(SUM(clubs),0) FROM agg_federation WHERE version_id = ?", latest)
        + one("SELECT COUNT(*) FROM club_rows WHERE version_id = ? AND federation_id IS NULL", latest),
    }
    bad = [k for k, v in checks.items() if v != clubs]
    if bad:
        raise BuildError("totals_mismatch", "totals differ from aggregates: " + ",".join(bad))
    findings = privacy.check_connection(conn)
    if findings:
        raise BuildError("privacy_check_failed", f"privacy check: {len(findings)} findings ({findings[0]['kind']})")
