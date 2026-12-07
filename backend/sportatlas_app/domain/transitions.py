"""Observed differences between two versions, on the registration key (BR-06, FR-H04).

Appeared / disappeared numbers are observed differences between two published states - never
administrative events and never dated.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, text

from ..methodology import load_methodology
from .context import Snapshot
from .filters import Filters

CHANGE_FIELDS = [
    "name_rev",
    "settlement_code",
    "municipality_code",
    "district_code",
    "sport_id",
    "entity_key",
    "benefit",
    "registration_date",
]
FIELD_LABEL = {
    "name_rev": "name",
    "settlement_code": "settlement",
    "municipality_code": "municipality",
    "district_code": "district",
    "sport_id": "sport",
    "entity_key": "legal_entity",
    "benefit": "benefit",
    "registration_date": "registration_date",
}


def _sql(where: str) -> str:
    any_changed = " OR ".join(f"a.{c} IS DISTINCT FROM b.{c}" for c in CHANGE_FIELDS)
    per_field = ", ".join(
        f"count(*) FILTER (WHERE a.{c} IS DISTINCT FROM b.{c}) AS changed_{FIELD_LABEL[c]}" for c in CHANGE_FIELDS
    )
    return f"""
    WITH a_all AS (SELECT * FROM core.registration_fact f WHERE f.revision_id = :rev AND f.snapshot_id = :a),
         b_all AS (SELECT * FROM core.registration_fact f WHERE f.revision_id = :rev AND f.snapshot_id = :b),
         a_sel AS (SELECT * FROM a_all f WHERE true {where}),
         b_sel AS (SELECT * FROM b_all f WHERE true {where}),
         both_sel AS (
             SELECT count(*) FILTER (WHERE NOT ({any_changed})) AS unchanged,
                    count(*) FILTER (WHERE {any_changed}) AS changed, {per_field}
             FROM a_sel a JOIN b_sel b ON a.reg_key = b.reg_key)
    SELECT
        (SELECT count(*) FROM a_sel) AS n_a,
        (SELECT count(*) FROM b_sel) AS n_b,
        (SELECT count(*) FROM a_sel WHERE reg_key IS NULL) AS unresolved_a,
        (SELECT count(*) FROM b_sel WHERE reg_key IS NULL) AS unresolved_b,
        (SELECT count(*) FROM b_sel b WHERE b.reg_key IS NOT NULL
            AND NOT EXISTS (SELECT 1 FROM a_all a WHERE a.reg_key = b.reg_key)) AS appeared,
        (SELECT count(*) FROM a_sel a WHERE a.reg_key IS NOT NULL
            AND NOT EXISTS (SELECT 1 FROM b_all b WHERE b.reg_key = a.reg_key)) AS disappeared,
        (SELECT count(*) FROM b_sel b WHERE b.reg_key IS NOT NULL
            AND EXISTS (SELECT 1 FROM a_all a WHERE a.reg_key = b.reg_key)
            AND NOT EXISTS (SELECT 1 FROM a_sel a WHERE a.reg_key = b.reg_key)) AS moved_in,
        (SELECT count(*) FROM a_sel a WHERE a.reg_key IS NOT NULL
            AND EXISTS (SELECT 1 FROM b_all b WHERE b.reg_key = a.reg_key)
            AND NOT EXISTS (SELECT 1 FROM b_sel b WHERE b.reg_key = a.reg_key)) AS moved_out,
        both_sel.*
    FROM both_sel
    """  # noqa: S608 - fixed column lists and a filter fragment built from fixed pieces


def transition(conn: Connection, revision_id: str, a: Snapshot, b: Snapshot, filters: Filters) -> dict[str, Any]:
    """Compare the two END STATES; intermediate transitions are never summed."""
    where, params = filters.where()
    row = dict(
        conn.execute(text(_sql(where)), {"rev": revision_id, "a": a.snapshot_id, "b": b.snapshot_id, **params}).mappings().one()
    )
    r = {k: int(v or 0) for k, v in row.items()}
    comparable_a, comparable_b = r["n_a"] - r["unresolved_a"], r["n_b"] - r["unresolved_b"]
    days = (b.sort_date - a.sort_date).days
    return {
        "a": a.public(),
        "b": b.public(),
        "days_between": days,
        "gap": days > int(load_methodology()["gap_break_days"]),
        "identical_files": b.duplicate_of == a.snapshot_id,
        "n_a": r["n_a"],
        "n_b": r["n_b"],
        "net_change": r["n_b"] - r["n_a"],
        "appeared": r["appeared"],
        "disappeared": r["disappeared"],
        "unchanged": r["unchanged"],
        "changed": r["changed"],
        "moved_in": r["moved_in"],
        "moved_out": r["moved_out"],
        "unresolved_a": r["unresolved_a"],
        "unresolved_b": r["unresolved_b"],
        "changed_by_field": {FIELD_LABEL[c]: r[f"changed_{FIELD_LABEL[c]}"] for c in CHANGE_FIELDS},
        "balance_ok": comparable_b == comparable_a + r["appeared"] + r["moved_in"] - r["disappeared"] - r["moved_out"],
    }


def consecutive(conn: Connection, revision_id: str, snaps: list[Snapshot], filters: Filters) -> list[dict[str, Any]]:
    return [transition(conn, revision_id, prev, nxt, filters) for prev, nxt in zip(snaps, snaps[1:])]
