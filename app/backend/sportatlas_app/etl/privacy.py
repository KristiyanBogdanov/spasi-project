"""Privacy checks on a database file (spec §4.7, §14, §15.1).

1. Every table and column is on the allowlist below (written independently of schema.sql on purpose).
2. No column carries a forbidden name from data-analysis/config/export_policy.json (except the two fields the
   specification explicitly stores: club name and registration number, §6.1).
3. No text value matches an e-mail or phone pattern.
"""
from __future__ import annotations

import sqlite3

from sportatlas.privacy import EMAIL_RE, PHONE_RE

from ..config import export_policy

ALLOWED_COLUMNS: dict[str, set[str]] = {
    "meta": {"key", "value"},
    "districts": {"code", "name"},
    "municipalities": {"code", "name", "district_code"},
    "settlements": {"ekatte", "name", "kind", "municipality_code"},
    "versions": {"id", "label", "precision", "as_of", "resource_id", "sha256", "retrieved_at", "legal_entities"},
    "sports": {"id", "name", "short_name", "slug"},
    "federations": {"id", "name", "short_name", "slug"},
    "club_rows": {"version_id", "row_no", "registration_no", "regno_valid", "prefix", "club_name", "sport_raw", "sport_id",
                  "federation_raw", "federation_id", "seat_raw", "municipality_raw", "district_raw", "settlement_ekatte",
                  "municipality_code", "district_code", "geo_level", "registration_date"},
    "deletion_rows": {"list_label", "row_no", "registration_no", "club_name", "stated_deletion_date", "reason_category",
                      "sport_raw", "seat_raw"},
    "deletion_records": {"id", "registration_no", "club_name", "deletion_date", "reason_category", "sport_raw", "sport_id",
                         "seat_raw", "municipality_code", "district_code", "first_list_label", "last_list_label"},
    "deletion_lists": {"label", "as_of", "resource_id", "sha256", "retrieved_at", "rows"},
    "version_totals": {"version_id", "clubs", "sports", "federations", "municipalities_with_club", "legal_entities", "added",
                       "removed"},
    "agg_muni": {"version_id", "municipality_code", "clubs", "sports"},
    "agg_district": {"version_id", "district_code", "clubs", "sports", "municipalities_with_club"},
    "agg_muni_sport": {"version_id", "municipality_code", "sport_id", "clubs"},
    "agg_district_sport": {"version_id", "district_code", "sport_id", "clubs"},
    "agg_national_sport": {"version_id", "sport_id", "clubs", "municipalities_with_club"},
    "agg_federation": {"version_id", "federation_id", "clubs"},
    "sync_state": {"resource_id", "kind", "label", "sha256", "retrieved_at", "status", "uri", "remote_updated_at",
                   "remote_version", "n_rows"},
    "sync_runs": {"id", "started_at", "finished_at", "status", "checked", "downloaded", "accepted", "quarantined", "published",
                  "reason_code", "message"},
}
# stored by the specification (§6.1) although the analysis export policy lists them for public aggregates
SPEC_ALLOWED_NAMES = {"club_name", "registration_no"}


def forbidden_names() -> set[str]:
    return set(export_policy()["forbidden_column_names"]) - SPEC_ALLOWED_NAMES


def check_connection(conn: sqlite3.Connection) -> list[dict]:
    findings: list[dict] = []
    forbidden = forbidden_names()
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
    text_cols: dict[str, list[str]] = {}
    for t in tables:
        cols = {r[1]: (r[2] or "").upper() for r in conn.execute(f'PRAGMA table_info("{t}")')}
        allowed = ALLOWED_COLUMNS.get(t)
        if allowed is None:
            findings.append({"kind": "unknown_table", "table": t})
            continue
        for c in cols:
            if c not in allowed:
                findings.append({"kind": "column_not_allowlisted", "table": t, "column": c})
            if c in forbidden:
                findings.append({"kind": "forbidden_column", "table": t, "column": c})
        text_cols[t] = [c for c, typ in cols.items() if typ in ("TEXT", "") and c in allowed]
    for t, cols in text_cols.items():
        for c in cols:
            for (value,) in conn.execute(f'SELECT DISTINCT "{c}" FROM "{t}" WHERE "{c}" IS NOT NULL'):
                if not isinstance(value, str):
                    continue
                if EMAIL_RE.search(value):
                    findings.append({"kind": "email_pattern", "table": t, "column": c})
                if PHONE_RE.search(value):
                    findings.append({"kind": "phone_pattern", "table": t, "column": c})
    return findings
