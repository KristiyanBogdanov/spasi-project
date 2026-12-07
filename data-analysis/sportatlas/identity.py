"""Identity rules: legal entities (EIK), registrations (registry number) and deletion matching."""
from __future__ import annotations

import difflib
import re

import pandas as pd

from .geo import norm_name
from .normalize import eik_check

RULES_VERSION = "identity-1.0"
NAME_STRONG = 0.90
NAME_WEAK = 0.60
_PUNCT = re.compile(r"[\"'„“”«»().,;:!?\-–—_/\\]+")


def name_key(name: str) -> str:
    """Comparison key for club names: case-folded, punctuation and repeated spaces removed."""
    return re.sub(r"\s+", " ", _PUNCT.sub(" ", (name or "").lower())).strip()


def name_similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return 1.0 if a == b else difflib.SequenceMatcher(None, a, b).ratio()


def is_placeholder_regno(regno: str) -> bool:
    """Numbers like '101-000' are used in deleted lists for mass deletions of a whole federation."""
    return bool(re.fullmatch(r"\d{3}-000", regno or ""))


def resolve_legal_entities(active: pd.DataFrame) -> pd.DataFrame:
    """Add eik_norm / legal_entity_id / legal_entity_rule.

    Rules (in order):
      stated_valid        9-digit EIK with a valid check digit                       -> EIK
      zero_padded         <9 digits that become valid when left-padded with zeros    -> padded EIK
      registration_history the stated value is empty/invalid, but exactly one valid EIK is observed for
                          the same registration number in other snapshots           -> that EIK
      unknown             otherwise: no legal entity id is fabricated (reported separately)
    """
    df = active.copy()
    padded = df["eik"].str.zfill(9)
    pad_ok = (df["eik_status"] == "short") & (padded.map(eik_check) == "valid9")
    df["eik_norm"] = df["eik"].where(df["eik_status"] == "valid9")
    df.loc[pad_ok, "eik_norm"] = padded[pad_ok]
    df["legal_entity_rule"] = "unknown"
    df.loc[df["eik_status"] == "valid9", "legal_entity_rule"] = "stated_valid"
    df.loc[pad_ok, "legal_entity_rule"] = "zero_padded"
    known = df[df["eik_norm"].notna() & df["regno_valid"]].groupby("registration_no")["eik_norm"].agg(lambda s: sorted(set(s)))
    single = known[known.map(len) == 1].map(lambda v: v[0])
    need = df["eik_norm"].isna() & df["regno_valid"] & df["registration_no"].isin(single.index)
    df["legal_entity_id"] = df["eik_norm"]
    df.loc[need, "legal_entity_id"] = df.loc[need, "registration_no"].map(single)
    df.loc[need, "legal_entity_rule"] = "registration_history"
    return df


def build_registration_history(active: pd.DataFrame, snapshots: pd.DataFrame) -> pd.DataFrame:
    """One row per registration number with what was observed across active snapshots."""
    meta = snapshots.set_index("snapshot_id")
    df = active[active["regno_valid"]].copy()
    df["seq"] = df["snapshot_id"].map(meta["seq"])
    df["period_start"] = df["snapshot_id"].map(meta["period_start"])
    df["period_end"] = df["snapshot_id"].map(meta["period_end"])
    df["name_key"] = df["club_name"].map(name_key)
    df["seat_norm"] = df["seat"].map(norm_name)
    df = df.sort_values("seq")
    g = df.groupby("registration_no")
    hist = pd.DataFrame({
        "prefix": g["prefix"].first(),
        "first_seen": g["snapshot_id"].first(),
        "last_seen": g["snapshot_id"].last(),
        "first_period_start": g["period_start"].first(),
        "last_period_start": g["period_start"].last(),
        "last_period_end": g["period_end"].last(),
        "n_snapshots": g["snapshot_id"].nunique(),
        "name_keys": g["name_key"].agg(lambda s: sorted(set(s))),
        "seats": g["seat_norm"].agg(lambda s: sorted(set(s))),
        "sports": g["sport_canonical"].agg(lambda s: sorted(set(s))),
        "last_legal_entity_id": g["legal_entity_id"].last(),
        "last_registration_date": g["registration_date"].last(),
        "registration_dates": g["registration_date"].agg(lambda s: sorted(set(x for x in s if x))),
    })
    return hist


def match_deletion_records(records: pd.DataFrame, hist: pd.DataFrame, active: pd.DataFrame,
                           snapshots: pd.DataFrame) -> pd.DataFrame:
    """Classify each deletion record as confirmed / probable / ambiguous / unmatched / conflict.

    Never links on name, settlement or prefix alone: the registry number (or, for placeholder numbers,
    the combination prefix + name + seat with exactly one candidate) is required. Names of
    representatives and contacts are not used.
    """
    by_prefix = {p: g for p, g in hist.groupby("prefix")}
    meta = snapshots.set_index("snapshot_id")
    presence = active[active["regno_valid"]][["registration_no", "snapshot_id", "registration_date"]].copy()
    presence["period_start"] = presence["snapshot_id"].map(meta["period_start"])
    pres_by_regno = {k: g for k, g in presence.groupby("registration_no")}
    out = []
    for rec in records.itertuples(index=False):
        res = {"deletion_record_id": rec.deletion_record_id, "match_status": "unmatched", "match_rule": "",
               "matched_registration_no": None, "name_similarity": None, "seat_equal": None,
               "sport_equal": None, "n_candidates": 0, "evidence": ""}
        nk, seat = name_key(rec.club_name), norm_name(rec.seat)
        prefix = rec.registration_no[:3]
        if not is_placeholder_regno(rec.registration_no) and rec.registration_no in hist.index:
            h = hist.loc[rec.registration_no]
            sim = max(name_similarity(nk, k) for k in h["name_keys"])
            seat_eq = seat in h["seats"]
            sport_eq = rec.sport_canonical in h["sports"]
            pres = pres_by_regno[rec.registration_no]
            later = pres[pres["period_start"] > rec.deletion_date] if rec.deletion_date else pres.iloc[0:0]
            res.update({"matched_registration_no": rec.registration_no, "name_similarity": round(sim, 3),
                        "seat_equal": seat_eq, "sport_equal": sport_eq, "n_candidates": 1})
            evidence = []
            timing_conflict = False
            if len(later):
                if rec.deletion_date in h["registration_dates"]:
                    # the stated deletion date equals the registration date: the date cannot be trusted,
                    # so timing is judged from when the record first appeared in a deleted list
                    evidence.append("deletion_date_equals_registration_date")
                    after_listing = pres[pres["period_start"] > rec.first_seen_period_end]
                    timing_conflict = bool(len(after_listing))
                elif (later["registration_date"].fillna("") > rec.deletion_date).all():
                    evidence.append("same_number_registered_again_after_deletion")
                elif (not rec.in_latest_list) and (later["period_start"] > rec.last_seen_period_end).all():
                    # the record left the cumulative deleted list and the number is active again
                    evidence.append("reinstated:removed_from_deleted_list_and_active_again")
                else:
                    timing_conflict = True
            if timing_conflict:
                res.update({"match_status": "conflict", "match_rule": "regno_present_in_active_after_deletion",
                            "evidence": f"active_in_{later['snapshot_id'].nunique()}_later_snapshots"})
            elif sim >= NAME_STRONG and seat_eq:
                res.update({"match_status": "confirmed", "match_rule": "regno+name+seat"})
            elif sim >= NAME_STRONG or (seat_eq and sim >= NAME_WEAK):
                res.update({"match_status": "probable", "match_rule": "regno+name_or_seat"})
            elif sim < NAME_WEAK and not seat_eq:
                res.update({"match_status": "conflict", "match_rule": "regno_matches_but_name_and_seat_differ"})
            else:
                res.update({"match_status": "probable", "match_rule": "regno+partial_agreement"})
            if evidence:
                res["evidence"] = "|".join(evidence)
        else:
            placeholder = is_placeholder_regno(rec.registration_no)
            pool = by_prefix.get(prefix)
            cands = []
            if pool is not None:
                for regno, h in pool.iterrows():
                    sim = max(name_similarity(nk, k) for k in h["name_keys"])
                    if sim >= NAME_STRONG and seat in h["seats"]:
                        if rec.deletion_date and h["first_period_start"] > rec.deletion_date:
                            continue  # first observed only after the deletion: cannot be the deleted entry
                        cands.append((regno, sim))
            res["n_candidates"] = len(cands)
            base = "placeholder_regno" if placeholder else "regno_never_observed_active"
            if len(cands) == 1:
                res.update({"match_status": "probable", "matched_registration_no": cands[0][0],
                            "match_rule": f"{base}:prefix+name+seat_unique_candidate",
                            "name_similarity": round(cands[0][1], 3), "seat_equal": True})
            elif len(cands) > 1:
                res.update({"match_status": "ambiguous", "match_rule": f"{base}:multiple_candidates"})
            else:
                res.update({"match_status": "unmatched", "match_rule": base})
        out.append(res)
    return pd.DataFrame(out)


def deletion_date_quality(records: pd.DataFrame) -> pd.Series:
    """Flag deletion dates that cannot be used as event dates.

    equals_registration_date : set by the matcher (evidence column)
    sequential_autofill_suspect: >= 8 records of one prefix first published in the same list whose dates
        are all different and form an unbroken run of consecutive days (spreadsheet fill-down pattern)
    """
    quality = pd.Series("ok", index=records.index)
    quality[records["deletion_date"].isna()] = "missing"
    quality[records["evidence"].fillna("").str.contains("deletion_date_equals_registration_date")] = "equals_registration_date"
    for _, grp in records[records["deletion_date"].notna()].groupby(["prefix", "first_seen"]):
        runs = grp.sort_values("deletion_date")
        dates = pd.to_datetime(runs["deletion_date"])
        block = (dates.diff().dt.days != 1).cumsum()
        for _, run in runs.groupby(block):
            if len(run) >= 8 and run["deletion_date"].nunique() == len(run):
                quality[run.index] = "sequential_autofill_suspect"
    return quality
