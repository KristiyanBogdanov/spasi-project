#!/usr/bin/env python3
"""OPTIONAL NSI module (--with-population): registry representation per 10 000 inhabitants.

Independent from the core analysis: it only reads core outputs and writes to its own locations.
Status: FOR APPROVAL BY THE LECTURER. Because the NSI licence forbids distributing derivative works,
tables and figures containing population-derived values are written to reports/private/optional_nsi/
(not committed); only coverage/manifest metadata goes to reports/tables/.

Usage: population.py [--fetch]   (--fetch downloads the NSI workbook; otherwise the cached copy is used)
"""
import argparse
import json

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.patches import Patch

import _bootstrap  # noqa: F401
from sportatlas import viz
from sportatlas.common import (NSI_RAW, PROCESSED_PRIVATE, REPORTS_PRIVATE, TABLES_DIR, atomic_write_bytes,
                               atomic_write_json, ensure_dirs, load_config, sha256_bytes, sha256_file, utc_now_iso)
from sportatlas.population import CENSUS_BASED_FROM, parse_population_workbook, reference_year_for
from sportatlas.portal import PoliteSession

URL = "https://www.nsi.bg/sites/default/files/files/data/timeseries/Pop_6.1.1_Pop_DR.xlsx"
PAGE = "https://www.nsi.bg/statistical-data/206/651"
LICENCE = "Лиценз за използването на статистическата информация на НСИ, версия 2.0 (11.08.2022)"
POP_DIR = NSI_RAW / "population"
OUT = REPORTS_PRIVATE / "optional_nsi"
GROUPS = [(0, 5000, "под 5 000"), (5000, 10000, "5 000–9 999"), (10000, 25000, "10 000–24 999"),
          (25000, 50000, "25 000–49 999"), (50000, 100000, "50 000–99 999"), (100000, 10**9, "100 000 и повече")]


def fetch(cfg) -> None:
    http = PoliteSession(cfg["http"])
    resp = http.request("GET", URL)
    body = resp.content
    ok = resp.status_code == 200 and body[:2] == b"PK"
    meta = {"url": URL, "landing_page": PAGE, "retrieved_at": utc_now_iso(), "http_status": resp.status_code,
            "content_type": resp.headers.get("Content-Type", ""), "last_modified": resp.headers.get("Last-Modified"),
            "bytes": len(body), "sha256": sha256_bytes(body), "accepted": ok}
    if ok:
        atomic_write_bytes(POP_DIR / "Pop_6.1.1_Pop_DR.xlsx", body)
        atomic_write_json(POP_DIR / "fetch_meta.json", meta)
    else:
        atomic_write_json(POP_DIR / "fetch_failed.json", meta)
    print(f"population fetch: status={resp.status_code} accepted={ok}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fetch", action="store_true")
    args = ap.parse_args(argv)
    ensure_dirs()
    viz.setup()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.fetch:
        fetch(load_config())
    path = POP_DIR / "Pop_6.1.1_Pop_DR.xlsx"
    if not path.exists():
        pd.DataFrame([{"source": "NSI", "url": URL, "status": "blocked", "reason": "workbook not in cache; run with --fetch"}]).to_csv(
            TABLES_DIR / "population_manifest.csv", index=False)
        print("population: BLOCKED (no cached workbook). Core analysis is unaffected.")
        return 0
    meta = json.loads((POP_DIR / "fetch_meta.json").read_text(encoding="utf-8")) if (POP_DIR / "fetch_meta.json").exists() else {}
    mun_ref = pd.read_csv(TABLES_DIR / "ekatte_municipalities.csv")
    dist_ref = mun_ref[["district_code", "district_name"]].drop_duplicates().rename(columns={"district_name": "name"})
    pop, checks = parse_population_workbook(path, mun_ref, dist_ref)
    pd.DataFrame([{"source": "НСИ", "dataset": "Население по области, общини, местоживеене и пол (към 31.12)",
                   "landing_page": PAGE, "download_url": URL, "format": "XLSX (16 листа: 2010–2025)",
                   "retrieved_at": meta.get("retrieved_at"), "http_status": meta.get("http_status"),
                   "last_modified": meta.get("last_modified"), "bytes": path.stat().st_size, "sha256": sha256_file(path),
                   "licence": LICENCE, "public_export": "blocked_pending_licence_clarification",
                   "territorial_codes_in_source": "none (names only; mapped to EKATTE by district+name)",
                   "status": "parsed"}]).to_csv(TABLES_DIR / "population_manifest.csv", index=False)
    checks.to_csv(TABLES_DIR / "population_coverage.csv", index=False)
    years = sorted(checks.loc[checks["sums_match_national"] & (checks["duplicate_codes"] == 0), "year"].tolist())

    A = pd.read_parquet(PROCESSED_PRIVATE / "active_enriched.parquet")
    snaps = pd.read_csv(PROCESSED_PRIVATE / "snapshots.csv", dtype={"resource_id": str})
    a_snaps = snaps[snaps["kind"] == "active"].sort_values("sort_date").reset_index(drop=True)
    mpop = pop[pop["level"] == "municipality"].dropna(subset=["municipality_code"])
    dpop = pop[pop["level"] == "district"]
    npop = pop[pop["level"] == "national"].set_index("year")["population"]

    # ---- national series per snapshot (historical mode: population date never later than the snapshot) ----
    nat = []
    for s in a_snaps.itertuples(index=False):
        y = reference_year_for(s.period_end, years)
        d = A[A["snapshot_id"] == s.snapshot_id]
        ent = d["legal_entity_id"].nunique()
        row = {"snapshot_label": s.snapshot_label, "period_end": s.period_end, "population_reference_date": f"{y}-12-31" if y else None,
               "lag_days": (pd.Timestamp(s.period_end) - pd.Timestamp(f"{y}-12-31")).days if y else None,
               "population_basis": ("census_2021_based" if y >= CENSUS_BASED_FROM else "pre_census_estimate_unrevised") if y else None,
               "population": int(npop[y]) if y else None, "distinct_validated_eik": int(ent), "registry_records": len(d)}
        row["clubs_per_10k"] = round(ent / row["population"] * 10000, 3) if row["population"] else None
        row["registration_records_per_10k"] = round(len(d) / row["population"] * 10000, 3) if row["population"] else None
        nat.append(row)
    nat = pd.DataFrame(nat)
    nat.to_csv(OUT / "nsi_national_per_10k_by_snapshot.csv", index=False)

    # ---- latest snapshot: districts and municipalities ----
    latest = a_snaps.iloc[-1]
    L = A[A["snapshot_id"] == latest.snapshot_id]
    y = reference_year_for(latest.period_end, years)
    ref_date = f"{y}-12-31"
    lag = (pd.Timestamp(latest.period_end) - pd.Timestamp(ref_date)).days
    d = dpop[dpop["year"] == y][["district_code", "name", "population"]].rename(columns={"name": "district_name"})
    d = d.merge(L.groupby("district_code").agg(distinct_validated_eik=("legal_entity_id", "nunique"), registry_records=("registration_no", "size")),
                left_on="district_code", right_index=True, how="left").fillna({"distinct_validated_eik": 0, "registry_records": 0})
    d["clubs_per_10k"] = (d["distinct_validated_eik"] / d["population"] * 10000).round(2)
    d["rank_absolute"] = d["distinct_validated_eik"].rank(ascending=False, method="min").astype(int)
    d["rank_per_10k"] = d["clubs_per_10k"].rank(ascending=False, method="min").astype(int)
    d["rank_shift"] = d["rank_absolute"] - d["rank_per_10k"]
    d["population_reference_date"], d["snapshot_label"] = ref_date, latest.snapshot_label
    d = d.sort_values("clubs_per_10k", ascending=False).reset_index(drop=True)
    d.to_csv(OUT / "nsi_district_per_10k_latest.csv", index=False)
    m = mpop[mpop["year"] == y][["municipality_code", "name", "district_code", "population"]]
    m = m.merge(L.groupby("municipality_code").agg(distinct_validated_eik=("legal_entity_id", "nunique"), registry_records=("registration_no", "size")),
                left_on="municipality_code", right_index=True, how="left").fillna({"distinct_validated_eik": 0, "registry_records": 0})
    m["clubs_per_10k"] = np.where(m["population"] > 0, (m["distinct_validated_eik"] / m["population"].where(m["population"] > 0) * 10000).round(2), np.nan)
    m["population_group"] = pd.cut(m["population"], [g[0] for g in GROUPS] + [10**9], labels=[g[2] for g in GROUPS], right=False)
    m["small_population_flag"] = m["population"] < 5000
    m["rank_absolute"] = m["distinct_validated_eik"].rank(ascending=False, method="min").astype(int)
    m["rank_per_10k"] = m["clubs_per_10k"].rank(ascending=False, method="min").astype(int)
    m = m.sort_values("clubs_per_10k", ascending=False).reset_index(drop=True)
    m.to_csv(OUT / "nsi_municipality_per_10k_latest.csv", index=False)
    grp = m.groupby("population_group", observed=True).agg(
        municipalities=("municipality_code", "size"), population=("population", "sum"), distinct_validated_eik=("distinct_validated_eik", "sum"),
        without_clubs=("distinct_validated_eik", lambda s: (s == 0).sum()), median_per_10k=("clubs_per_10k", "median"),
        q25_per_10k=("clubs_per_10k", lambda s: s.quantile(0.25)), q75_per_10k=("clubs_per_10k", lambda s: s.quantile(0.75)),
        max_per_10k=("clubs_per_10k", "max")).reset_index()
    grp["group_per_10k"] = (grp["distinct_validated_eik"] / grp["population"] * 10000).round(2)
    grp.to_csv(OUT / "nsi_population_groups_latest.csv", index=False)

    # ---- effect of the census break: 04.2022 snapshot with 31.12.2021 (historical) vs 31.12.2022 (ex-post) ----
    brk = []
    base = A[A["snapshot_id"] == "A_2022-04"]
    for yy, mode in ((2021, "historical_rule (pre-census, unrevised)"), (2022, "ex_post (first census-based year)")):
        if yy in years:
            dd = dpop[dpop["year"] == yy].set_index("district_code")["population"]
            ent = base.groupby("district_code")["legal_entity_id"].nunique()
            r = (ent / dd * 10000)
            brk.append({"snapshot_label": "2022-04", "population_reference_date": f"{yy}-12-31", "mode": mode,
                        "national_population": int(npop[yy]), "national_clubs_per_10k": round(base["legal_entity_id"].nunique() / npop[yy] * 10000, 3),
                        "district_rate_min": round(r.min(), 2), "district_rate_max": round(r.max(), 2)})
    if 2021 in years and 2022 in years:
        p21 = dpop[dpop["year"] == 2021].set_index("district_code")["population"]
        p22 = dpop[dpop["year"] == 2022].set_index("district_code")["population"]
        ch = ((p22 - p21) / p21 * 100).round(2)
        brk.append({"snapshot_label": "-", "population_reference_date": "2021-12-31 vs 2022-12-31", "mode": "population change across the break, %",
                    "national_population": int(npop[2022] - npop[2021]), "national_clubs_per_10k": round((npop[2022] - npop[2021]) / npop[2021] * 100, 2),
                    "district_rate_min": ch.min(), "district_rate_max": ch.max()})
    pd.DataFrame(brk).to_csv(OUT / "nsi_census_break_effect.csv", index=False)

    # ---- figures (private) ----
    ds = d.sort_values("clubs_per_10k")
    fig, ax = plt.subplots(figsize=(8.6, 7.6))
    fig.subplots_adjust(top=0.875, bottom=0.12, left=0.2, right=0.9)
    ax.barh(ds["district_name"], ds["clubs_per_10k"], color=viz.SERIES[0], height=0.62)
    for name, v, ra in zip(ds["district_name"], ds["clubs_per_10k"], ds["rank_absolute"]):
        ax.text(v + 0.08, name, f"{v:.1f}  (по брой: №{ra})", va="center", fontsize=7.5, color=viz.TEXT2)
    nat_rate = L["legal_entity_id"].nunique() / npop[y] * 10000
    ax.axvline(nat_rate, color=viz.TEXT2, lw=0.9, ls="--")
    ax.text(nat_rate, len(ds) - 0.3, f" общо за страната: {nat_rate:.1f}", fontsize=8, color=viz.TEXT2, va="bottom")
    ax.grid(axis="y", visible=False)
    ax.set_xlim(0, ds["clubs_per_10k"].max() * 1.28)
    ax.set_xlabel("ЮЛ с валиден ЕИК на 10 000 души")
    viz.titled(fig, "NSI (незадължително). Клубове на 10 000 души по области",
               f"Различни ЮЛ с валиден ЕИК към {latest.snapshot_label} / население към {ref_date} × 10 000 (отстояние {lag} дни)",
               "Показателят измерва регистърно представителство спрямо население, не спортна активност или достъпност. За одобрение от преподавателя.",
               source="Източници: Регистър на спортните клубове (ММС, data.egov.bg); население – НСИ. Собствени изчисления.", top=0.99)
    viz.save(fig, OUT / "nsi_district_per_10k.png")
    try:
        lau = gpd.read_file(next((NSI_RAW / "extracted" / "spatial_lau_2024").glob("*.gpkg")))
        g = lau.merge(m[["municipality_code", "clubs_per_10k", "distinct_validated_eik"]], left_on="Identifier", right_on="municipality_code", how="left")
        bins, names = [0.0001, 3, 6, 9, 12, 10**6], ["до 3", "3–6", "6–9", "9–12", "над 12"]
        fig, ax = plt.subplots(figsize=(10, 6.9))
        fig.subplots_adjust(top=0.9, bottom=0.085, left=0.0, right=0.8)
        g[g["distinct_validated_eik"] == 0].plot(ax=ax, color=viz.NEUTRAL_LIGHT, edgecolor="#bdbdbd", linewidth=0.3, hatch="////")
        handles = [Patch(facecolor=viz.NEUTRAL_LIGHT, edgecolor="#bdbdbd", hatch="////", label=f"0 ({int((g['distinct_validated_eik'] == 0).sum())})")]
        for (lo, hi), col, n in zip(zip(bins[:-1], bins[1:]), viz.SEQ_STEPS, names):
            part = g[(g["clubs_per_10k"] >= lo) & (g["clubs_per_10k"] < hi) & (g["distinct_validated_eik"] > 0)]
            if len(part):
                part.plot(ax=ax, color=col, edgecolor=viz.SURFACE, linewidth=0.3)
            handles.append(Patch(facecolor=col, label=f"{n} ({len(part)})"))
        lau.dissolve("DistrictCode").boundary.plot(ax=ax, color="#4d4d4d", linewidth=0.6)
        ax.set_axis_off()
        ax.legend(handles=handles, title="ЮЛ на 10 000 души\n(в скоби: брой общини)", loc="center left", bbox_to_anchor=(0.97, 0.5), fontsize=8, title_fontsize=8)
        viz.titled(fig, "NSI (незадължително). Клубове на 10 000 души по общини", f"ЮЛ с валиден ЕИК към {latest.snapshot_label} / население към {ref_date}",
                   "В малки общини един клуб променя показателя силно (вж. флаг small_population_flag). За одобрение от преподавателя.",
                   source="Източници: Регистър на спортните клубове (ММС); население и граници – НСИ. Собствени изчисления.", top=0.99)
        viz.save(fig, OUT / "nsi_municipality_per_10k_map.png")
    except Exception as exc:
        print(f"population map skipped: {type(exc).__name__}")

    corr = float(np.corrcoef(d["rank_absolute"], d["rank_per_10k"])[0, 1])
    key = {"snapshot_label": latest.snapshot_label, "population_reference_date": ref_date, "lag_days": int(lag),
           "national_population": int(npop[y]), "national_clubs_per_10k": round(float(nat_rate), 3),
           "district_top3_per_10k": d.head(3)[["district_name", "clubs_per_10k", "rank_absolute"]].to_dict("records"),
           "district_bottom3_per_10k": d.tail(3)[["district_name", "clubs_per_10k", "rank_absolute"]].to_dict("records"),
           "sofia_capital": d[d["district_code"] == "SOF"][["clubs_per_10k", "rank_absolute", "rank_per_10k"]].to_dict("records"),
           "districts_rank_shift_ge_5": int((d["rank_shift"].abs() >= 5).sum()),
           "max_rank_gain": d.sort_values("rank_shift").iloc[-1][["district_name", "rank_absolute", "rank_per_10k"]].to_dict(),
           "max_rank_loss": d.sort_values("rank_shift").iloc[0][["district_name", "rank_absolute", "rank_per_10k"]].to_dict(),
           "rank_correlation_abs_vs_per_10k": round(corr, 3),
           "district_rate_min": float(d["clubs_per_10k"].min()), "district_rate_max": float(d["clubs_per_10k"].max()),
           "municipalities_mapped": int(m["municipality_code"].nunique()), "municipalities_small_population": int(m["small_population_flag"].sum()),
           "top10_municipalities_per_10k_small_pop": int(m.head(10)["small_population_flag"].sum()),
           "years_available": years, "census_break": brk, "population_groups": grp.round(2).to_dict("records")}
    (OUT / "nsi_key_metrics.json").write_text(json.dumps(key, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"population: years={years[0]}-{years[-1]} ok={len(years)}/{len(checks)}; latest uses {ref_date} (lag {lag} d); "
          f"national per 10k={nat_rate:.2f}; outputs in {OUT.relative_to(REPORTS_PRIVATE.parent)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
