"""Canonical sport and federation labels per registry prefix (moved from scripts/normalize.py)."""
from __future__ import annotations

import difflib

import pandas as pd

from .identity import name_key

MAPPING_VERSION = "mapping-1.0"


def label_mapping(df: pd.DataFrame, column: str, seq: pd.Series, labels: pd.Series, kind: str) -> pd.DataFrame:
    """Versioned mapping of raw labels per registry prefix.

    canonical = the label used by the prefix in the latest snapshot where the prefix occurs.
    A label seen in a single snapshot on at most 2 rows is an anomaly and is kept as stated.
    """
    d = df[df["regno_valid"]].assign(seq=df["snapshot_id"].map(seq))
    g = (d.groupby(["prefix", column]).agg(rows=("seq", "size"), n_snapshots=("seq", "nunique"),
                                            first_seq=("seq", "min"), last_seq=("seq", "max")).reset_index())
    rows = []
    for prefix, grp in g.groupby("prefix"):
        nonempty = grp[grp[column] != ""]
        regular = nonempty[~((nonempty["n_snapshots"] == 1) & (nonempty["rows"] <= 2) & (len(nonempty) > 1))]
        if regular.empty:
            regular = nonempty
        canon = regular.sort_values(["last_seq", "rows"]).iloc[-1][column] if len(regular) else ""
        for r in grp.itertuples(index=False):
            raw = getattr(r, column)
            if raw == "":
                rule, target, conf = "empty_filled_from_prefix", canon, "medium"
            elif raw == canon:
                rule, target, conf = "exact", canon, "high"
            elif r.n_snapshots == 1 and r.rows <= 2:
                rule, target, conf = "anomaly_kept_as_stated", raw, "low"
            else:
                sim = difflib.SequenceMatcher(None, name_key(raw), name_key(canon)).ratio()
                if kind == "federation":
                    rule = "spelling_variant" if sim >= 0.85 else "renamed_within_prefix"
                else:
                    rule = "relabelled_within_prefix"
                target, conf = canon, "high" if sim >= 0.85 else "medium"
            rows.append({"prefix": prefix, "raw_value": raw, "canonical_value": target, "rule": rule,
                         "confidence": conf, "valid_from": labels[r.first_seq], "valid_to": labels[r.last_seq],
                         "n_snapshots": r.n_snapshots, "rows_total": r.rows, "mapping_version": MAPPING_VERSION})
    return pd.DataFrame(rows)
