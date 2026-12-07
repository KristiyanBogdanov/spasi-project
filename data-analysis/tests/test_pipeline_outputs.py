"""Integration checks on the real pipeline outputs. Skipped when the private cache/outputs are absent."""
import json
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
T = ROOT / "reports" / "tables"
P = ROOT / "data" / "processed" / "private"
pytestmark = pytest.mark.skipif(not (T / "findings.csv").exists() or not (P / "active_enriched.parquet").exists(),
                                reason="pipeline outputs not available (run scripts/run_all.py first)")


def read(name, **kw):
    return pd.read_csv(T / name, **kw)


def test_local_control_values_reproduced_without_adjustment():
    ctrl = read("control_values.csv")
    assert len(ctrl) >= 12 and ctrl["match"].all(), ctrl[~ctrl["match"]]


def test_no_rows_lost_between_file_and_tables():
    fp = read("file_profile.csv")
    assert (fp["records_parsed"] == fp["rows_after_processing"]).all()
    assert (fp["wrong_width_records"] == 0).all() and (fp["blank_records"] == 0).all()
    active = pd.read_parquet(P / "active_long.parquet")
    assert len(active) == fp.loc[fp["kind"] == "active", "records_parsed"].sum()
    qc = read("quality_checks.csv")
    assert qc.loc[qc["severity"] == "error", "passed"].all()


def test_manifest_lists_every_discovered_resource():
    man = read("resource_manifest.csv", dtype=str)
    portal = man[man["source"] == "data.egov.bg"]
    disc = json.loads((ROOT / "data/raw/private/egov/state/discovery.json").read_text(encoding="utf-8"))
    assert set(portal["resource_id"]) == {str(r["id"]) for r in disc["resources"]}
    assert int(disc["total_records_reported"]) == portal["resource_id"].nunique()
    assert portal["status"].isin(["accepted", "quarantined"]).all()
    assert (portal.loc[portal["status"] == "accepted", "sha256"].str.len() == 64).all()
    assert not (portal["api_rows_crosscheck"] == "MISMATCH").any()


def test_registration_number_unique_in_every_active_snapshot():
    iq = read("identity_quality.csv")
    assert (iq["registration_no_duplicated_rows"] == 0).all()
    assert (iq["legal_entities_distinct"] + iq["rows_without_legal_entity"] <= iq["rows"]).all()


def test_transition_balance_for_all_pairs():
    t = read("snapshot_transitions.csv")
    assert t["balance_ok"].all()
    assert (t["n_next_comparable"] == t["n_prev_comparable"] + t["appeared"] - t["disappeared"]).all()
    assert (t["unchanged"] + t["changed"] + t["disappeared"] == t["n_prev_comparable"]).all()
    assert (t["disappeared_with_matched_deletion_record"] + t["disappeared_without_deletion_record"] == t["disappeared"]).all()


def test_national_totals_reconcile_with_regional_tables():
    summary = read("snapshot_summary.csv").set_index("snapshot_label")["registry_records"]
    dist = read("q2_district_counts_by_snapshot.csv")
    assert (dist.groupby("snapshot_label")["records"].sum().reindex(summary.index) == summary).all()
    mun = read("q2_municipality_counts_latest.csv")
    latest = summary.index[-1]
    unknown = read("geo_coverage.csv").set_index("snapshot_label").loc[latest, ["district_only", "unknown"]].sum()
    assert mun["records"].sum() + unknown == summary[latest]
    assert len(mun) == 265 and mun["municipality_code"].is_unique


def test_zero_and_unknown_are_kept_apart():
    mun = read("q2_municipality_counts_latest.csv")
    zero = read("q4_municipalities_without_records_latest.csv")
    assert set(zero["municipality_code"]) == set(mun.loc[mun["records"] == 0, "municipality_code"])
    dist = read("q2_district_counts_by_snapshot.csv")
    # unknown geography, if any, is its own row and never merged into a real district
    assert set(dist["district_code"]) - {"unknown"} == set(read("ekatte_municipalities.csv")["district_code"])


def test_geography_coverage_threshold():
    cov = read("geo_coverage.csv")
    assert cov["settlement"].sum() / cov["rows"].sum() > 0.999  # all snapshots together
    assert (cov["settlement"] / cov["rows"]).min() > 0.98  # worst single snapshot (small early files)
    assert (cov["unknown"] == 0).all()  # every record is placed at least at district level
    latest = cov.iloc[-1]
    assert latest["settlement"] == latest["rows"]
    assert (cov[["settlement", "municipality_only", "district_only", "unknown"]].sum(axis=1) == cov["rows"]).all()


def test_cumulative_deleted_lists_are_not_summed():
    totals = read("deletion_event_totals.csv").set_index("metric")["value"]
    latest_rows = read("snapshot_summary.csv")["deleted_list_rows"].dropna().iloc[-1]
    assert totals["in_latest_list"] == latest_rows
    assert totals["deletion_records_distinct_across_all_lists"] == totals["in_latest_list"] + totals["no_longer_in_latest_list"]
    assert totals["deletion_records_distinct_across_all_lists"] < totals["rows_summed_over_all_lists_NOT_a_count_of_events"]
    dm = read("deletion_event_summary.csv")
    assert dm["deletion_records_dated"].sum() == totals["with_usable_date"]
    recs = pd.read_parquet(P / "deletion_records.parquet")
    assert not (recs["match_status"] == "ambiguous").any() or recs.loc[recs["match_status"] == "ambiguous", "matched_registration_no"].isna().all()
    assert recs.loc[recs["match_status"] == "unmatched", "matched_registration_no"].isna().all()


def test_missing_years_are_not_interpolated():
    ys = read("yearly_series.csv").set_index("year")
    assert ys.loc[[2023, 2024], "registry_records"].isna().all()
    assert ys.loc[[2023, 2024], "note"].str.contains("not interpolated").all()
    cov = read("month_coverage.csv").set_index("month")
    assert not cov.loc["2022-05":"2024-12", "has_active_snapshot"].any()


def test_findings_are_traceable():
    f = read("findings.csv")
    assert f["ID"].is_unique and f[["claim", "metric_id", "period", "evidence_path", "confidence", "limitation"]].notna().all().all()
    for paths in f["evidence_path"]:
        for p in paths.split(";"):
            assert (ROOT / p.strip()).exists(), p


def test_public_export_is_clean_and_private_data_is_ignored_by_git():
    chk = read("public_export_check.csv")
    assert chk["passed"].all(), chk
    assert len(read("public_export_findings.csv")) == 0
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for needle in ("data/raw/", "data/processed/private/", "reports/private/"):
        assert needle in gitignore
    public = ROOT / "data" / "public"
    forbidden = set(json.loads((ROOT / "config/export_policy.json").read_text(encoding="utf-8"))["forbidden_column_names"])
    for csv_path in public.glob("*.csv"):
        assert not (set(pd.read_csv(csv_path, nrows=0).columns) & forbidden), csv_path.name


def test_core_does_not_depend_on_population_module():
    for script in ("profile.py", "normalize.py", "history.py", "analyze.py"):
        src = (ROOT / "scripts" / script).read_text(encoding="utf-8")
        assert "population" not in src.replace("small_population", ""), script
