#!/usr/bin/env python3
"""Offline step 4: exploratory analysis for questions Q1-Q11 (tables, figures, findings.csv).

Core analysis only: uses the sports registry snapshots plus EKATTE/boundaries as reference data.
"""
import json
import re

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.patches import Patch

import _bootstrap  # noqa: F401
from sportatlas import viz
from sportatlas.common import FIGURES_DIR, NSI_RAW, PROCESSED_PRIVATE, PUBLIC_DIR, TABLES_DIR, ensure_dirs

SMALL_BASE = 10
BASELINES = [("A_2022-04", "W1"), ("A_2025-01", "W2")]  # compared with the latest snapshot
REASON_RULES = [  # (category, regex on the reason text) - first match wins; several matches => 'multiple'
    ("membership_terminated_by_federation", r"^Прекратено членство"),
    ("expelled_by_federation", r"^Изключен"),
    ("minister_order", r"^Заповед\s*№\s*РД"),
    ("court_ruling", r"^Определение\s*№"),
    ("zfvs_new_federation_licence", r"^На основание чл\..*издаване на лиценз"),
    ("zfvs_article_only", r"^На основание чл\.[^-]*ЗФВС\s*$"),
]
REASON_BG = {
    "membership_terminated_by_federation": "Прекратено членство във федерацията",
    "expelled_by_federation": "Изключване от федерацията",
    "minister_order": "Заповед на министъра (във връзка със ЗФВС)",
    "court_ruling": "Съдебно определение (адм. дело)",
    "zfvs_new_federation_licence": "ЗФВС – издаден лиценз на друга федерация",
    "zfvs_article_only": "Само позоваване на член от ЗФВС",
    "other": "Друго / некатегоризирано",
    "unknown": "Без посочено основание",
}


def classify_reason(text: str) -> str:
    if not text:
        return "unknown"
    hits = [cat for cat, rx in REASON_RULES if re.search(rx, text)]
    return hits[0] if len(hits) == 1 else ("multiple" if hits else "other")


def hhi(counts: pd.Series) -> float:
    s = counts / counts.sum()
    return float((s ** 2).sum())


def pct(a, b):
    return round(100 * a / b, 2) if b else None


def main() -> int:
    ensure_dirs()
    viz.setup()
    A = pd.read_parquet(PROCESSED_PRIVATE / "active_enriched.parquet")
    R = pd.read_parquet(PROCESSED_PRIVATE / "deletion_records.parquet")
    snaps = pd.read_csv(PROCESSED_PRIVATE / "snapshots.csv", dtype={"resource_id": str})
    a_snaps = snaps[snaps["kind"] == "active"].sort_values("sort_date").reset_index(drop=True)
    label = dict(zip(a_snaps["snapshot_id"], a_snaps["snapshot_label"]))
    pend = dict(zip(a_snaps["snapshot_id"], a_snaps["period_end"]))
    latest_id = a_snaps["snapshot_id"].iloc[-1]
    L = A[A["snapshot_id"] == latest_id]
    latest_label = label[latest_id]
    summary = pd.read_csv(TABLES_DIR / "snapshot_summary.csv")
    trans = pd.read_csv(TABLES_DIR / "snapshot_transitions.csv")
    mun_ref = pd.read_csv(TABLES_DIR / "ekatte_municipalities.csv")
    dist_ref = mun_ref[["district_code", "district_name"]].drop_duplicates().sort_values("district_code")
    dname = dict(zip(dist_ref["district_code"], dist_ref["district_name"]))
    mname = dict(zip(mun_ref["municipality_code"], mun_ref["name"]))
    findings, metrics = [], {}

    def finding(fid, q, claim, metric_id, value, unit, period, evidence, confidence, limitation, use):
        findings.append({"ID": fid, "question": q, "claim": claim, "metric_id": metric_id, "value": value,
                         "unit": unit, "period": period, "evidence_path": evidence, "confidence": confidence,
                         "limitation": limitation, "practical_use": use})
        metrics[metric_id] = value

    # =============== Q1: records and legal entities over time ===============
    q1 = summary[["snapshot_label", "period_end", "precision", "registry_records", "legal_entities_distinct",
                  "records_without_legal_entity", "identical_to"]].copy()
    q1["records_minus_entities"] = q1["registry_records"] - q1["legal_entities_distinct"] - q1["records_without_legal_entity"]
    q1.to_csv(TABLES_DIR / "q1_records_entities_by_snapshot.csv", index=False)
    x = pd.to_datetime(summary["period_end"])
    gap_after = trans.index[trans["days_between_period_ends"] > 200].tolist()
    fig, ax = plt.subplots(figsize=(9.2, 4.6))
    fig.subplots_adjust(top=0.80, bottom=0.2, left=0.08, right=0.97)
    seg_start = 0
    bounds = [g + 1 for g in gap_after] + [len(x)]
    for b in bounds:  # one line segment per uninterrupted run; nothing is drawn across the archive gap
        ax.plot(x[seg_start:b], summary["registry_records"][seg_start:b], color=viz.SERIES[0], lw=2, marker="o", ms=3.5)
        seg_start = b
    for g in gap_after:
        ax.axvspan(x[g], x[g + 1], color=viz.NEUTRAL_LIGHT, zorder=0)
        ax.text(x[g] + (x[g + 1] - x[g]) / 2, summary["registry_records"].max() * 0.42,
                "няма публикувани версии\n(05.2022 – 12.2024)", ha="center", va="center", color=viz.TEXT2, fontsize=8)
    ax.annotate(f"{int(summary['registry_records'].iloc[-1]):,}".replace(",", " "), (x.iloc[-1], summary["registry_records"].iloc[-1]),
                xytext=(-4, 8), textcoords="offset points", ha="right", fontsize=9, color=viz.TEXT)
    ramp_end = summary[summary["snapshot_label"] == "2020-12"].iloc[0]
    ax.annotate(f"12.2020: {int(ramp_end['registry_records']):,}".replace(",", " "), (pd.Timestamp(ramp_end["period_end"]), ramp_end["registry_records"]),
                xytext=(8, -14), textcoords="offset points", fontsize=8, color=viz.TEXT2)
    ax.set_ylim(0, None)
    ax.set_ylabel("брой записи")
    viz.titled(fig, "Q1. Брой вписани записи в регистъра по публикувани версии",
               f"Регистърни записи към датата на всяка от {len(summary)} версии (07.2019 – {latest_label}); точките са реални версии",
               "Различните ЮЛ (валиден ЕИК) съвпадат с записите с разлика ≤ 8 във всяка версия (виж таблицата). "
               "Ръстът 2019–2020 отразява запълването на новия регистър, не нови клубове.")
    viz.save(fig, FIGURES_DIR / "q1_records_over_time.png")
    first, last = summary.iloc[0], summary.iloc[-1]
    base22 = summary[summary["snapshot_label"] == "2022-04"].iloc[0]
    finding("F01", "Q1", f"Към {latest_label} регистърът съдържа {int(last['registry_records'])} записа за {int(last['legal_entities_distinct'])} различни юридически лица с валиден ЕИК; "
            f"записите без установимо ЮЛ са {int(last['records_without_legal_entity'])}.", "q1_records_latest", int(last["registry_records"]), "регистърни записи",
            latest_label, "reports/tables/q1_records_entities_by_snapshot.csv; reports/figures/q1_records_over_time.png", "high",
            "Записът е вписване, не действащ клуб; едно ЮЛ може да има повече от едно вписване (6 ЮЛ с по 2 вписвания).", "Базов показател за национален overview.")
    finding("F02", "Q1", f"Между 04.2022 ({int(base22['registry_records'])}) и {latest_label} ({int(last['registry_records'])}) записите нарастват с {int(last['registry_records'] - base22['registry_records'])} "
            f"({pct(last['registry_records'] - base22['registry_records'], base22['registry_records'])}%). За периода 05.2022–12.2024 няма публикувана версия.",
            "q1_growth_2022_04_to_latest_pct", pct(last["registry_records"] - base22["registry_records"], base22["registry_records"]), "%",
            f"2022-04 → {latest_label}", "reports/tables/snapshot_summary.csv", "high",
            "Нетно изменение между две наблюдавани състояния; междинната траектория е ненаблюдавана.", "Показване на динамика само между реални версии.")
    # evidence that the 2019-2020 ramp-up is re-registration of existing clubs
    adm = A[A["snapshot_id"] == "A_2020-12"]["federation_admission"].str.extract(r"((?:19|20)\d{2})")[0]
    adm_share = pct((adm.dropna().astype(int) < 2019).sum(), adm.notna().sum())
    metrics["q1_share_admitted_to_federation_before_2019_in_2020_12"] = adm_share
    metrics["q1_admission_year_parsed_share_2020_12"] = pct(adm.notna().sum(), len(adm))

    # =============== Q2: territorial concentration ===============
    def by_district(d):
        g = d.groupby("district_code", dropna=False).agg(records=("registration_no", "size"),
                                                         legal_entities=("legal_entity_id", "nunique")).reset_index()
        g["district_code"] = g["district_code"].fillna("unknown")
        return g
    rows = []
    for sid in a_snaps["snapshot_id"]:
        g = by_district(A[A["snapshot_id"] == sid])
        g = dist_ref.merge(g, on="district_code", how="outer")
        g["district_name"] = g["district_name"].fillna("(неизвестна)")
        g[["records", "legal_entities"]] = g[["records", "legal_entities"]].fillna(0).astype(int)
        g["share_of_records"] = (g["records"] / g["records"].sum()).round(5)
        g.insert(0, "snapshot_label", label[sid])
        rows.append(g)
    dist_all = pd.concat(rows, ignore_index=True)
    dist_all.to_csv(TABLES_DIR / "q2_district_counts_by_snapshot.csv", index=False)
    dl = dist_all[dist_all["snapshot_label"] == latest_label].sort_values("records", ascending=False).reset_index(drop=True)
    assert dl["records"].sum() == len(L), "district totals must reconcile with the national total"
    ml = (L.groupby("municipality_code", dropna=False).agg(records=("registration_no", "size"),
                                                           legal_entities=("legal_entity_id", "nunique"),
                                                           sports=("sport_canonical", "nunique")).reset_index())
    mun_latest = mun_ref.merge(ml, on="municipality_code", how="left")
    mun_latest[["records", "legal_entities", "sports"]] = mun_latest[["records", "legal_entities", "sports"]].fillna(0).astype(int)
    mun_latest["share_of_records"] = (mun_latest["records"] / len(L)).round(5)
    mun_latest = mun_latest.sort_values(["records", "municipality_code"], ascending=[False, True]).reset_index(drop=True)
    unknown_mun = int(L["municipality_code"].isna().sum())
    assert mun_latest["records"].sum() + unknown_mun == len(L)
    mun_latest.to_csv(TABLES_DIR / "q2_municipality_counts_latest.csv", index=False)
    conc = []
    for sid in a_snaps["snapshot_id"]:
        d = A[A["snapshot_id"] == sid]
        dc = d.groupby("district_code").size().sort_values(ascending=False)
        mc = d.groupby("municipality_code").size().sort_values(ascending=False)
        conc.append({"snapshot_label": label[sid], "records": len(d),
                     "district_top1_share": round(dc.iloc[0] / len(d), 4), "district_top5_share": round(dc.iloc[:5].sum() / len(d), 4),
                     "district_top10_share": round(dc.iloc[:10].sum() / len(d), 4),
                     "municipality_top1_share": round(mc.iloc[0] / len(d), 4), "municipality_top5_share": round(mc.iloc[:5].sum() / len(d), 4),
                     "municipality_top10_share": round(mc.iloc[:10].sum() / len(d), 4),
                     "municipalities_with_records": int(mc.size), "records_unknown_municipality": int(d["municipality_code"].isna().sum())})
    conc = pd.DataFrame(conc)
    conc.to_csv(TABLES_DIR / "q2_concentration_by_snapshot.csv", index=False)
    cl = conc.iloc[-1]

    fig, ax = plt.subplots(figsize=(8.4, 7.4))
    fig.subplots_adjust(top=0.875, bottom=0.11, left=0.2, right=0.93)
    d_sorted = dl.sort_values("records")
    ax.barh(d_sorted["district_name"], d_sorted["records"], color=viz.SERIES[0], height=0.62)
    for name, v, sh in zip(d_sorted["district_name"], d_sorted["records"], d_sorted["share_of_records"]):
        ax.text(v + 12, name, f"{v}  ({sh * 100:.1f}%)", va="center", fontsize=7.5, color=viz.TEXT2)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("брой регистърни записи")
    ax.set_xlim(0, dl["records"].max() * 1.16)
    viz.titled(fig, "Q2. Регистърни записи по области", f"Брой вписани записи по област на седалището към {latest_label} (общо {len(L)})",
               "Областта е по седалище на клуба (ЕКАТТЕ), не по място на тренировки. Сборът по области = националния сбор; неизвестни: 0.", top=0.99)
    viz.save(fig, FIGURES_DIR / "q2_district_bar.png")
    finding("F03", "Q2", f"Към {latest_label} област {dl['district_name'][0]} концентрира {dl['records'][0]} записа ({dl['share_of_records'][0] * 100:.1f}%); "
            f"първите 5 области държат {cl['district_top5_share'] * 100:.1f}%, а първите 10 – {cl['district_top10_share'] * 100:.1f}% от всички записи.",
            "q2_district_top5_share", round(cl["district_top5_share"] * 100, 2), "% от записите", latest_label,
            "reports/tables/q2_district_counts_by_snapshot.csv; reports/figures/q2_district_bar.png", "high",
            "Концентрация по седалище; без отчитане на населението (вж. незадължителния NSI модул).", "Класация и карта по области.")
    finding("F04", "Q2", f"Първите 10 общини държат {cl['municipality_top10_share'] * 100:.1f}% от записите; Столична община сама – {cl['municipality_top1_share'] * 100:.1f}%.",
            "q2_municipality_top10_share", round(cl["municipality_top10_share"] * 100, 2), "% от записите", latest_label,
            "reports/tables/q2_concentration_by_snapshot.csv; reports/tables/q2_municipality_counts_latest.csv", "high",
            "Седалище ≠ място на дейност.", "Обосновава карта на ниво община и филтър по община.")

    c22 = conc[conc["snapshot_label"] == "2022-04"].iloc[0]
    finding("F14", "Q2", f"Концентрацията нараства: делът на Столична община е {c22['municipality_top1_share'] * 100:.1f}% през 04.2022 и {cl['municipality_top1_share'] * 100:.1f}% към {latest_label}; "
            f"делът на първите 10 общини – от {c22['municipality_top10_share'] * 100:.1f}% на {cl['municipality_top10_share'] * 100:.1f}%, а общините с поне един запис намаляват от {int(c22['municipalities_with_records'])} на {int(cl['municipalities_with_records'])} "
            f"при ръст на записите от {int(c22['records'])} на {int(cl['records'])}.", "q2_municipalities_with_records_change", int(cl["municipalities_with_records"] - c22["municipalities_with_records"]), "общини",
            f"2022-04 → {latest_label}", "reports/tables/q2_concentration_by_snapshot.csv", "high",
            "Сравнение на две наблюдавани състояния по седалище; не показва къде реално се спортува.", "Индикатор за концентрация в overview; сравнение между версии.")

    # =============== Q4: municipalities without records / selected sports ===============
    zero = mun_latest[mun_latest["records"] == 0][["municipality_code", "name", "district_code", "district_name"]]
    zero.to_csv(TABLES_DIR / "q4_municipalities_without_records_latest.csv", index=False)
    zero_by_d = (mun_latest.assign(zero=mun_latest["records"] == 0).groupby(["district_code", "district_name"])
                 .agg(municipalities=("zero", "size"), without_records=("zero", "sum")).reset_index())
    zero_by_d.to_csv(TABLES_DIR / "q4_zero_municipalities_by_district.csv", index=False)
    sc = L.groupby("sport_canonical").agg(records=("registration_no", "size"), districts=("district_code", "nunique"),
                                         municipalities=("municipality_code", "nunique"), settlements=("settlement_ekatte", "nunique")).reset_index()
    sc["municipalities_without_this_sport"] = len(mun_ref) - sc["municipalities"]
    sc["districts_without_this_sport"] = 28 - sc["districts"]
    sc = sc.sort_values("records", ascending=False).reset_index(drop=True)
    sc.to_csv(TABLES_DIR / "q4_sport_coverage_latest.csv", index=False)
    one_sport = int((mun_latest["sports"] == 1).sum())
    finding("F05", "Q4", f"В {len(zero)} от {len(mun_ref)} общини ({pct(len(zero), len(mun_ref))}%) няма нито един вписан запис със седалище в общината към {latest_label}; "
            f"в още {one_sport} общини е вписана само една спортна категория.", "q4_municipalities_without_records", len(zero), "общини", latest_label,
            "reports/tables/q4_municipalities_without_records_latest.csv; reports/figures/q2_municipality_map.png", "high",
            f"Нула по седалище не означава липса на спорт в общината (клуб от съседна община може да тренира там). Неизвестна община: {unknown_mun} записа.",
            "Списък/карта на общини без вписан клуб; филтър по спорт.")

    # =============== Q3: sport diversity by district ===============
    div = []
    for code, d in L.groupby("district_code"):
        c = d["sport_canonical"].value_counts()
        div.append({"district_code": code, "district_name": dname[code], "records": len(d), "sports_distinct": int(c.size),
                    "top_sport": c.index[0], "top_sport_share": round(c.iloc[0] / len(d), 4), "hhi": round(hhi(c), 4),
                    "effective_number_of_sports": round(1 / hhi(c), 2),
                    "sports_distinct_raw_labels": int(d.loc[d["sport"] != "", "sport"].nunique())})
    div = pd.DataFrame(div).sort_values("sports_distinct", ascending=False).reset_index(drop=True)
    div.to_csv(TABLES_DIR / "q3_district_diversity_latest.csv", index=False)
    ds = L.groupby(["district_code", "sport_canonical"]).size().reset_index(name="records")
    ds["district_name"] = ds["district_code"].map(dname)
    ds["share_in_district"] = (ds["records"] / ds["district_code"].map(L.groupby("district_code").size())).round(5)
    ds.to_csv(TABLES_DIR / "q3_district_sport_matrix_latest.csv", index=False)
    top_sports = sc["sport_canonical"].head(15).tolist()
    order_d = dl["district_code"].tolist()
    mat = ds.pivot(index="district_code", columns="sport_canonical", values="share_in_district").reindex(index=order_d, columns=top_sports).fillna(0)
    fig, ax = plt.subplots(figsize=(9.6, 8.2))
    fig.subplots_adjust(top=0.80, bottom=0.12, left=0.17, right=0.93)
    im = ax.imshow(mat.values * 100, cmap=viz.SEQ_CMAP, aspect="auto", vmin=0, vmax=np.ceil(mat.values.max() * 100 / 5) * 5)
    ax.set_xticks(range(len(top_sports)), [s if len(s) < 22 else s[:20] + "…" for s in top_sports], rotation=40, ha="left", fontsize=8)
    ax.xaxis.tick_top()
    ax.set_yticks(range(len(order_d)), [f"{dname[c]} ({int(n)})" for c, n in zip(order_d, dl['records'])], fontsize=8)
    ax.grid(False)
    ax.set_xticks(np.arange(-0.5, len(top_sports)), minor=True)
    ax.set_yticks(np.arange(-0.5, len(order_d)), minor=True)
    ax.grid(which="minor", color=viz.SURFACE, linewidth=2)
    ax.tick_params(which="both", length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    cb = fig.colorbar(im, ax=ax, orientation="horizontal", fraction=0.022, pad=0.015, aspect=55)
    cb.set_label("дял от записите в областта, %", fontsize=8)
    cb.outline.set_visible(False)
    viz.titled(fig, "Q3. Спортен профил на областите", f"Дял на 15-те най-масови спортни категории в записите на всяка област към {latest_label}; в скоби – брой записи",
               "Категориите са тези на регистъра („Спорт/сходни спортове“), след версионирано нормализиране. Знаменател: записите в областта.", top=0.992)
    viz.save(fig, FIGURES_DIR / "q3_heatmap_district_sport.png")
    foot = sc[sc["sport_canonical"] == "футбол"].iloc[0]
    n_foot_top = int((div["top_sport"] == "футбол").sum())
    finding("F06", "Q3", f"Футболът е водеща категория в {n_foot_top} от 28 области; дялът на водещата категория варира от {div['top_sport_share'].min() * 100:.1f}% до {div['top_sport_share'].max() * 100:.1f}% "
            f"(общо {int(foot['records'])} записа, {pct(foot['records'], len(L))}% от всички). Броят различни категории по области е от {div['sports_distinct'].min()} до {div['sports_distinct'].max()}.",
            "q3_football_share_national", pct(foot["records"], len(L)), "% от записите", latest_label,
            "reports/tables/q3_district_diversity_latest.csv; reports/figures/q3_heatmap_district_sport.png", "high",
            "Разнообразието следва размера на областта; категориите са регистърни (една федерация ≈ една категория), а не отделни дисциплини.",
            "Heatmap спорт × област; профил на област.")
    metrics["q3_all_districts_top_sport_is_football"] = bool((div["top_sport"] == "футбол").all())
    metrics["q3_corr_records_vs_distinct_sports"] = round(float(np.corrcoef(div["records"], div["sports_distinct"])[0, 1]), 3)

    # =============== Q5: change between comparable snapshots ===============
    def change_table(level_col, ref, names, base_id):
        b = A[A["snapshot_id"] == base_id].groupby(level_col).agg(base_records=("registration_no", "size"), base_entities=("legal_entity_id", "nunique"))
        c = L.groupby(level_col).agg(latest_records=("registration_no", "size"), latest_entities=("legal_entity_id", "nunique"))
        t = ref.merge(b, left_on=names, right_index=True, how="left").merge(c, left_on=names, right_index=True, how="left").fillna(0)
        for col in ("base_records", "base_entities", "latest_records", "latest_entities"):
            t[col] = t[col].astype(int)
        t["abs_change_records"] = t["latest_records"] - t["base_records"]
        t["pct_change_records"] = [round(100 * a / b, 1) if b else None for a, b in zip(t["abs_change_records"], t["base_records"])]
        t["pct_note"] = ["undefined (base=0)" if b == 0 else ("small base (<%d)" % SMALL_BASE if b < SMALL_BASE else "") for b in t["base_records"]]
        t["abs_change_entities"] = t["latest_entities"] - t["base_entities"]
        return t
    for base_id, tag in BASELINES:
        dt = change_table("district_code", dist_ref, "district_code", base_id)
        dt.insert(0, "window", f"{label[base_id]} -> {latest_label}")
        dt.sort_values("abs_change_records", ascending=False).to_csv(TABLES_DIR / f"q5_district_change_{tag}.csv", index=False)
        mt = change_table("municipality_code", mun_ref, "municipality_code", base_id)
        mt.insert(0, "window", f"{label[base_id]} -> {latest_label}")
        mt.sort_values("abs_change_records", ascending=False).to_csv(TABLES_DIR / f"q5_municipality_change_{tag}.csv", index=False)
        if tag == "W1":
            d_w1, m_w1 = dt, mt
    dsort = d_w1.sort_values("abs_change_records")
    fig, ax = plt.subplots(figsize=(8.4, 7.4))
    fig.subplots_adjust(top=0.875, bottom=0.11, left=0.2, right=0.93)
    colors = [viz.DIV_POS if v >= 0 else viz.DIV_NEG for v in dsort["abs_change_records"]]
    ax.barh(dsort["district_name"], dsort["abs_change_records"], color=colors, height=0.62)
    span = dsort["abs_change_records"].abs().max()
    for name, v, p in zip(dsort["district_name"], dsort["abs_change_records"], dsort["pct_change_records"]):
        # negative bars are short: their label goes to the right of the zero line so it never covers the axis labels
        ax.text(max(v, 0) + span * 0.012, name, f"{v:+d} ({p:+.1f}%)", va="center", ha="left", fontsize=7.5, color=viz.TEXT2)
    ax.axvline(0, color=viz.TEXT2, lw=0.8)
    ax.grid(axis="y", visible=False)
    ax.set_xlim(min(dsort["abs_change_records"].min() * 1.6, -span * 0.12), span * 1.2)
    ax.set_xlabel("изменение в броя записи")
    viz.titled(fig, "Q5. Изменение на регистърните записи по области", f"Абсолютно и процентно изменение между версиите 04.2022 и {latest_label}",
               "Сравняват се две наблюдавани състояния; между 05.2022 и 12.2024 няма версии. Изменението е нетно (нови вписвания минус заличавания).", top=0.99)
    viz.save(fig, FIGURES_DIR / "q5_district_change.png")
    grew, fell = int((d_w1["abs_change_records"] > 0).sum()), int((d_w1["abs_change_records"] < 0).sum())
    top_g, top_f = d_w1.sort_values("abs_change_records").iloc[-1], d_w1.sort_values("abs_change_records").iloc[0]
    mg, mf, m0 = int((m_w1["abs_change_records"] > 0).sum()), int((m_w1["abs_change_records"] < 0).sum()), int((m_w1["abs_change_records"] == 0).sum())
    finding("F07", "Q5", f"Между 04.2022 и {latest_label} записите нарастват в {grew} и намаляват в {fell} от 28 области; най-голям абсолютен ръст има {top_g['district_name']} "
            f"({int(top_g['abs_change_records']):+d}, {top_g['pct_change_records']:+.1f}%), най-голям спад – {top_f['district_name']} ({int(top_f['abs_change_records']):+d}, {top_f['pct_change_records']:+.1f}%). "
            f"На ниво община: ръст в {mg}, спад в {mf}, без промяна в {m0}.", "q5_districts_with_growth", grew, "области", f"2022-04 → {latest_label}",
            "reports/tables/q5_district_change_W1.csv; reports/tables/q5_municipality_change_W1.csv; reports/figures/q5_district_change.png", "high",
            "Нетно изменение на вписванията по седалище; при бази под 10 процентът е маркиран като нестабилен, при база 0 – неопределен.",
            "Сравнение между две избрани версии; карта на изменението.")

    # =============== Q6: geographic reach of sports ===============
    def reach(sid):
        d = A[A["snapshot_id"] == sid]
        return d.groupby("sport_canonical").agg(records=("registration_no", "size"), districts=("district_code", "nunique"),
                                                municipalities=("municipality_code", "nunique"), prefixes=("prefix", lambda s: "|".join(sorted(set(s.dropna())))))
    r0, r1 = reach("A_2022-04"), reach(latest_id)
    rc = r0.add_suffix("_2022_04").join(r1.add_suffix("_latest"), how="outer")
    for c in ("records", "districts", "municipalities"):
        rc[[f"{c}_2022_04", f"{c}_latest"]] = rc[[f"{c}_2022_04", f"{c}_latest"]].fillna(0).astype(int)
        rc[f"{c}_change"] = rc[f"{c}_latest"] - rc[f"{c}_2022_04"]
    rc["category_note"] = ""
    rc.loc[rc["records_2022_04"] == 0, "category_note"] = "category absent in 04.2022 (new federation/licence)"
    rc.loc[rc["records_latest"] == 0, "category_note"] = "category absent in latest snapshot"
    changed_prefix = rc["prefixes_2022_04"].fillna("") != rc["prefixes_latest"].fillna("")
    rc.loc[changed_prefix & (rc["category_note"] == ""), "category_note"] = "federation prefix set changed (re-licensing) - compare with care"
    sm = pd.read_csv(TABLES_DIR / "sport_mapping.csv", dtype=str, keep_default_na=False)
    relabelled = set(sm[sm["rule"] == "relabelled_within_prefix"]["canonical_value"])
    rc.loc[rc.index.isin(relabelled), "category_note"] = rc.loc[rc.index.isin(relabelled), "category_note"].str.cat(
        ["label changed over time (mapped to latest label)"] * int(rc.index.isin(relabelled).sum()), sep="; ").str.strip("; ")
    rc = rc.reset_index().sort_values("municipalities_change", ascending=False)
    rc.to_csv(TABLES_DIR / "q6_sport_reach_change.csv", index=False)
    comparable = rc[(rc["records_2022_04"] > 0) & (rc["records_latest"] > 0)]
    movers = pd.concat([comparable.head(8), comparable.tail(6)]).drop_duplicates("sport_canonical").sort_values("municipalities_change")
    fig, ax = plt.subplots(figsize=(8.8, 6.4))
    fig.subplots_adjust(top=0.84, bottom=0.14, left=0.33, right=0.95)
    for i, r in enumerate(movers.itertuples()):
        up = r.municipalities_change >= 0
        ax.plot([r.municipalities_2022_04, r.municipalities_latest], [i, i], color=viz.DIV_POS if up else viz.DIV_NEG, lw=2, zorder=2)
        ax.scatter([r.municipalities_2022_04], [i], s=42, color=viz.SURFACE, edgecolor=viz.TEXT2, linewidth=1.2, zorder=3)
        ax.scatter([r.municipalities_latest], [i], s=42, color=viz.DIV_POS if up else viz.DIV_NEG, zorder=3)
        ax.text(max(r.municipalities_2022_04, r.municipalities_latest) + 2.5, i, f"{r.municipalities_change:+d}", va="center", fontsize=8, color=viz.TEXT2)
    ax.set_yticks(range(len(movers)), [s if len(s) < 40 else s[:38] + "…" for s in movers["sport_canonical"]], fontsize=8)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("брой общини с поне един вписан запис")
    ax.legend(handles=[plt.Line2D([], [], marker="o", ls="", mfc=viz.SURFACE, mec=viz.TEXT2, label="04.2022"),
                       plt.Line2D([], [], marker="o", ls="", color=viz.DIV_POS, label=f"{latest_label} (ръст)"),
                       plt.Line2D([], [], marker="o", ls="", color=viz.DIV_NEG, label=f"{latest_label} (спад)")],
              loc="center right", fontsize=8)
    viz.titled(fig, "Q6. Географски обхват на спортовете", f"Брой общини с поне един вписан запис: 04.2022 спрямо {latest_label} (категории с най-голямо изменение)",
               "Само категории, налични и в двете версии. Смяна на лицензирана федерация (напр. шахмат, автомобилен спорт) променя състава на категорията.", top=0.99)
    viz.save(fig, FIGURES_DIR / "q6_sport_reach_change.png")
    best = comparable.iloc[0]
    worst = comparable.iloc[-1]
    stable = comparable[comparable["category_note"] == ""]
    sb, sw = stable.iloc[0], stable.iloc[-1]
    finding("F08", "Q6", f"Най-голямо разширяване на обхвата има „{best['sport_canonical']}“: от {int(best['municipalities_2022_04'])} на {int(best['municipalities_latest'])} общини "
            f"({int(best['municipalities_change']):+d}); най-голямо свиване – „{worst['sport_canonical']}“ ({int(worst['municipalities_2022_04'])} → {int(worst['municipalities_latest'])}, {int(worst['municipalities_change']):+d}); и двете категории са със сменен лиценз на федерация. "
            f"Сред категориите без смяна на федерация: „{sb['sport_canonical']}“ ({int(sb['municipalities_2022_04'])} → {int(sb['municipalities_latest'])}, {int(sb['municipalities_change']):+d}) и „{sw['sport_canonical']}“ ({int(sw['municipalities_2022_04'])} → {int(sw['municipalities_latest'])}, {int(sw['municipalities_change']):+d}).",
            "q6_top_reach_gain_municipalities", int(best["municipalities_change"]), "общини", f"2022-04 → {latest_label}",
            "reports/tables/q6_sport_reach_change.csv; reports/figures/q6_sport_reach_change.png", "medium",
            "Обхват по седалище; промени в лицензите на федерациите и в наименованието на категориите влияят на сравнимостта (вж. колона category_note).",
            "Сравнение на обхвата на спорт между две версии.")

    # =============== Q7 / Q8 / Q9: registration and deletion events ===============
    ev = pd.read_csv(TABLES_DIR / "registration_event_summary.csv")
    dm = pd.read_csv(TABLES_DIR / "deletion_event_summary.csv")
    fig, axes = plt.subplots(2, 1, figsize=(9.4, 6.6), sharex=True)
    fig.subplots_adjust(top=0.845, bottom=0.14, left=0.08, right=0.98, hspace=0.3)
    ex = pd.to_datetime(ev["month"] + "-15")
    axes[0].bar(ex, ev["registrations_observed_in_any_snapshot"], width=24, color=viz.SERIES[0])
    axes[0].set_title("Вписвания по месец на „Дата на регистриране“ (всички номера, наблюдавани в поне една версия)", fontsize=9, loc="left", color=viz.TEXT)
    dx = pd.to_datetime(dm["month"] + "-15")
    axes[1].bar(dx, dm["deletion_records_dated"], width=24, color=viz.SERIES[1])
    axes[1].set_title("Заличавания по месец на „Дата заличаване“ (уникални записи от всички списъци, с надеждна дата)", fontsize=9, loc="left", color=viz.TEXT)
    for ax in axes:
        ax.axvspan(pd.Timestamp("2022-05-01"), pd.Timestamp("2024-12-31"), color=viz.NEUTRAL_LIGHT, zorder=0)
        ax.grid(axis="x", visible=False)
        ax.set_ylabel("брой")
    axes[0].text(pd.Timestamp("2023-09-01"), ev["registrations_observed_in_any_snapshot"].max() * 0.7,
                 "без версии на регистъра:\nвидими са само вписвания,\nоцелели до 01.2025", ha="center", fontsize=8, color=viz.TEXT2)
    viz.titled(fig, "Q7. Вписвания и заличавания във времето", "Изрично посочени в регистъра дати на събития, по месеци (01.2019 – 09.2026); две отделни скали",
               "Сивата зона е период без публикувани версии. Изключени са 64 заличавания с ненадеждна дата. Събитията не са пълен поток: вж. historical_methodology.md.", top=0.99)
    viz.save(fig, FIGURES_DIR / "q7_events_timeline.png")
    peak = ev.sort_values("registrations_observed_in_any_snapshot", ascending=False).iloc[0]
    y1920 = int(ev[ev["month"].between("2019-01", "2020-12")]["registrations_observed_in_any_snapshot"].sum())
    total_reg = int(ev["registrations_observed_in_any_snapshot"].sum())
    finding("F09", "Q7", f"От {total_reg} наблюдавани регистрационни номера {y1920} ({pct(y1920, total_reg)}%) са с дата на регистриране през 2019–2020 г. (пик: {peak['month']} – {int(peak['registrations_observed_in_any_snapshot'])}); "
            f"{metrics['q1_share_admitted_to_federation_before_2019_in_2020_12']}% от записите във версия 12.2020 са с членство във федерация отпреди 2019 г.",
            "q7_share_registrations_2019_2020", pct(y1920, total_reg), "% от наблюдаваните номера", "2019-01 → 2026-09",
            "reports/tables/registration_event_summary.csv; reports/figures/q7_events_timeline.png", "high",
            "Интерпретацията „пререгистрация по новия ЗФВС“ е подкрепена от датите на членство, но не е изрично записана в данните. Вписвания, заличени през 05.2022–12.2024 преди да попаднат във версия, не се виждат.",
            "Серия на събитията отделно от серията на състоянията; обяснителна бележка за 2019–2020.")

    R["reason_category"] = R["deletion_reason"].map(classify_reason)
    R["year"] = R["deletion_date"].str[:4]
    ok = R[R["deletion_date_quality"] == "ok"]
    rc9 = R.groupby("reason_category").agg(deletion_records=("deletion_record_id", "size"), with_usable_date=("deletion_date_quality", lambda s: (s == "ok").sum()),
                                           sports=("sport_canonical", "nunique")).reset_index()
    rc9["share"] = (rc9["deletion_records"] / len(R)).round(4)
    rc9["category_bg"] = rc9["reason_category"].map(REASON_BG).fillna(rc9["reason_category"])
    rc9 = rc9.sort_values("deletion_records", ascending=False)
    rc9.to_csv(TABLES_DIR / "q9_deletion_reason_categories.csv", index=False)
    R["cited_zfvs_article"] = R["deletion_reason"].str.extract(r"(чл\.\s*\d+[а-я]?(?:,\s*ал\.\s*\d+)?(?:,\s*т\.\s*\d+)?)")[0].str.replace(r"\s+", " ", regex=True)
    (R.groupby(["reason_category", "cited_zfvs_article"], dropna=False).size().reset_index(name="deletion_records")
     .to_csv(TABLES_DIR / "q9_reason_cited_articles.csv", index=False))
    ys = ok.groupby(["year", "sport_canonical"]).size().reset_index(name="deletion_records")
    ys.to_csv(TABLES_DIR / "q8_deletions_by_year_sport.csv", index=False)
    yr = ok.groupby(["year", "reason_category"]).size().unstack(fill_value=0)
    yr.to_csv(TABLES_DIR / "q8_deletions_by_year_reason.csv")
    td = ok.groupby("deletion_date").agg(deletion_records=("deletion_record_id", "size"), sports=("sport_canonical", "nunique"),
                                         top_sport=("sport_canonical", lambda s: s.mode().iloc[0]),
                                         top_reason=("reason_category", lambda s: s.mode().iloc[0])).reset_index().sort_values("deletion_records", ascending=False)
    td["share_of_dated_records"] = (td["deletion_records"] / len(ok)).round(4)
    td.head(25).to_csv(TABLES_DIR / "q8_deletions_top_dates.csv", index=False)
    sport_tot = ok["sport_canonical"].value_counts()
    top5 = sport_tot.head(5).index.tolist()
    piv = ok.assign(s=ok["sport_canonical"].where(ok["sport_canonical"].isin(top5), "други спортове")).groupby(["year", "s"]).size().unstack(fill_value=0)
    piv = piv.reindex(columns=top5 + ["други спортове"]).fillna(0)
    fig, ax = plt.subplots(figsize=(8.8, 5.2))
    fig.subplots_adjust(top=0.80, bottom=0.17, left=0.08, right=0.72)
    bottom = np.zeros(len(piv))
    cols = viz.SERIES[:5] + [viz.NEUTRAL]
    for c, col in zip(piv.columns, cols):
        ax.bar(piv.index, piv[c], bottom=bottom, color=col, width=0.62, edgecolor=viz.SURFACE, linewidth=1.5, label=c if len(c) < 30 else c[:28] + "…")
        bottom += piv[c].values
    for xi, tot in zip(piv.index, bottom):
        ax.text(xi, tot + 3, str(int(tot)), ha="center", fontsize=8, color=viz.TEXT2)
    ax.grid(axis="x", visible=False)
    ax.set_ylabel("брой записи за заличаване")
    h, lab_ = ax.get_legend_handles_labels()
    ax.legend(h[::-1], lab_[::-1], loc="upper left", bbox_to_anchor=(1.01, 1.0), fontsize=8)
    partial = f"{latest_label[:4]} е непълна година (списък към {latest_label})"
    viz.titled(fig, "Q8. Заличавания по година и спорт", f"Уникални записи за заличаване с надеждна дата (n={len(ok)}), по година на заличаване",
               f"{partial}. Заличаване = вписано обстоятелство, не доказано прекратяване на дейност. Не е изчислен „процент заличени“ – липсва съпоставима рискова съвкупност.", top=0.99)
    viz.save(fig, FIGURES_DIR / "q8_deletions_by_year_sport.png")
    t1 = td.iloc[0]
    top3_share = pct(td["deletion_records"].head(3).sum(), len(ok))
    finding("F10", "Q8", f"Заличаванията са силно концентрирани в отделни дати и федерации: трите най-масови дати покриват {top3_share}% от {len(ok)} датирани записа "
            f"(най-голяма: {t1['deletion_date']} – {int(t1['deletion_records'])} записа, „{t1['top_sport']}“). Водещи спортове: " +
            ", ".join(f"{s} ({int(n)})" for s, n in sport_tot.head(3).items()) + ".", "q8_top3_dates_share", top3_share, "% от датираните записи",
            "2020-01 → 2026-07", "reports/tables/q8_deletions_top_dates.csv; reports/tables/q8_deletions_by_year_sport.csv; reports/figures/q8_deletions_by_year_sport.png", "high",
            "Масовите заличавания следват решения за цели федерации (лиценз/членство), не индивидуални събития на клубове; 64 записа са с ненадеждна дата и са изключени от времевите серии.",
            "Отделна серия „заличавания“ с анотации за масови административни събития.")
    r1 = rc9.iloc[0]
    fed_driven = int(rc9[rc9["reason_category"].isin(["membership_terminated_by_federation", "expelled_by_federation"])]["deletion_records"].sum())
    finding("F11", "Q9", f"От {len(R)} уникални записа за заличаване {fed_driven} ({pct(fed_driven, len(R))}%) посочват прекратено членство или изключване от федерацията; "
            f"останалите се позовават на заповед на министъра, съдебно определение или разпоредба на ЗФВС. Некатегоризирани: {int(rc9[rc9['reason_category'].isin(['other', 'multiple', 'unknown'])]['deletion_records'].sum())}.",
            "q9_share_federation_membership_reasons", pct(fed_driven, len(R)), "% от записите", "всички списъци 10.2021 – " + latest_label,
            "reports/tables/q9_deletion_reason_categories.csv; reports/tables/q9_reason_cited_articles.csv", "high",
            "Категориите са по текста на посоченото основание (правила в analyze.py: REASON_RULES); юридическото основание не е непременно реалната причина.",
            "Разбивка на основанията в страницата за заличавания.")

    # =============== Q10: benefit type and federations ===============
    ben = (A.groupby(["snapshot_id", "benefit"]).size().unstack(fill_value=0).reindex(a_snaps["snapshot_id"]))
    ben.insert(0, "snapshot_label", [label[s] for s in ben.index])
    ben.to_csv(TABLES_DIR / "q10_benefit_by_snapshot.csv", index=False)
    fed = L.groupby(["prefix", "federation_canonical", "sport_canonical"]).agg(
        records=("registration_no", "size"), districts=("district_code", "nunique"), municipalities=("municipality_code", "nunique"),
        private_benefit=("benefit", lambda s: (s == "частна").sum()), commercial_tz=("benefit", lambda s: (s == "ТЗ").sum())).reset_index()
    fed["share_of_records"] = (fed["records"] / len(L)).round(5)
    fed["private_benefit_share"] = (fed["private_benefit"] / fed["records"]).round(4)
    fed = fed.sort_values("records", ascending=False).reset_index(drop=True)
    fed.to_csv(TABLES_DIR / "q10_federations_latest.csv", index=False)
    bl = L["benefit"].value_counts()
    fed20 = fed[fed["records"] >= 20].sort_values("private_benefit_share", ascending=False)
    fig, ax = plt.subplots(figsize=(8.6, 6.6))
    fig.subplots_adjust(top=0.86, bottom=0.12, left=0.36, right=0.93)
    f15 = fed.head(15).sort_values("records")
    ax.barh([s if len(s) < 42 else s[:40] + "…" for s in f15["sport_canonical"]], f15["records"], color=viz.SERIES[0], height=0.62)
    for i, (v, sh) in enumerate(zip(f15["records"], f15["share_of_records"])):
        ax.text(v + 6, i, f"{v} ({sh * 100:.1f}%)", va="center", fontsize=8, color=viz.TEXT2)
    ax.grid(axis="y", visible=False)
    ax.set_xlim(0, f15["records"].max() * 1.17)
    ax.set_xlabel("брой регистърни записи")
    viz.titled(fig, "Q10. Най-големи федерации по брой членуващи клубове", f"15-те федерации (спортни категории) с най-много вписани записи към {latest_label}",
               f"Общо {fed['prefix'].nunique()} федерации (префикси на регистрационния номер). Един запис = вписване на клуб към една федерация.", top=0.99)
    viz.save(fig, FIGURES_DIR / "q10_federations_top15.png")
    finding("F12", "Q10", f"Към {latest_label}: {int(bl.get('обществена', 0))} записа ({pct(bl.get('обществена', 0), len(L))}%) са сдружения в обществена полза, {int(bl.get('частна', 0))} ({pct(bl.get('частна', 0), len(L))}%) – в частна полза, "
            f"{int(bl.get('ТЗ', 0))} са търговски дружества (ТЗ), {int(bl.get('unknown', 0) + bl.get('unrecognized', 0))} са без разпознаваема стойност. "
            f"{fed['prefix'].nunique()} федерации; трите най-големи държат {pct(fed['records'].head(3).sum(), len(L))}% от записите.",
            "q10_public_benefit_share", pct(bl.get("обществена", 0), len(L)), "% от записите", latest_label,
            "reports/tables/q10_benefit_by_snapshot.csv; reports/tables/q10_federations_latest.csv; reports/figures/q10_federations_top15.png", "medium",
            "Значението на „ТЗ“ (търговско дружество по Търговския закон) е извод от стойностите и ЗФВС, не е описано в метаданните на набора.",
            "Филтър по федерация; показател „вид полза“ само като описателен.")

    # =============== map (municipalities) and boundary check ===============
    geo_check = []
    try:
        lau_path = next((NSI_RAW / "extracted" / "spatial_lau_2024").glob("*.gpkg"), None)
        if lau_path is None:
            import py7zr
            out = NSI_RAW / "extracted" / "spatial_lau_2024"
            out.mkdir(parents=True, exist_ok=True)
            with py7zr.SevenZipFile(NSI_RAW / "spatial_lau_2024.7z") as z:
                z.extractall(out)
            lau_path = next(out.glob("*.gpkg"))
        lau = gpd.read_file(lau_path)
        codes_b, codes_e = set(lau["Identifier"]), set(mun_ref["municipality_code"])
        wgs = lau.to_crs(4326)
        simp = lau.copy()
        simp["geometry"] = simp.geometry.simplify(150, preserve_topology=True)
        gj_path = PROCESSED_PRIVATE / "municipalities_wgs84_simplified.geojson"
        simp.to_crs(4326)[["Identifier", "Name", "DistrictCode", "geometry"]].to_file(gj_path, driver="GeoJSON")
        back = gpd.read_file(gj_path)
        b = wgs.total_bounds
        geo_check = [
            ("source_file", lau_path.name), ("source_crs_epsg", lau.crs.to_epsg()), ("features", len(lau)),
            ("geometries_valid_source", bool(lau.geometry.is_valid.all())),
            ("codes_in_boundaries_not_in_ekatte", len(codes_b - codes_e)), ("codes_in_ekatte_not_in_boundaries", len(codes_e - codes_b)),
            ("geojson_crs_epsg", back.crs.to_epsg()), ("geojson_features", len(back)),
            ("geojson_geometries_valid", bool(back.geometry.is_valid.all())), ("geojson_empty_geometries", int(back.geometry.is_empty.sum())),
            ("geojson_bounds_lon_lat", f"{b[0]:.3f},{b[1]:.3f},{b[2]:.3f},{b[3]:.3f}"),
            ("geojson_size_kb_simplified_150m", round(gj_path.stat().st_size / 1024)),
            ("boundary_reference_date", "2024-12-31 (v2024.1)"), ("ekatte_reference", "archive 2025 (state at 31.12.2025)"),
        ]
        m = lau.merge(mun_latest[["municipality_code", "records"]], left_on="Identifier", right_on="municipality_code", how="left")
        bins = [1, 3, 10, 25, 100, 10**6]
        names = ["1–2", "3–9", "10–24", "25–99", "100+"]
        fig, ax = plt.subplots(figsize=(10, 6.9))
        fig.subplots_adjust(top=0.9, bottom=0.085, left=0.0, right=0.8)
        m[m["records"] == 0].plot(ax=ax, color=viz.NEUTRAL_LIGHT, edgecolor="#bdbdbd", linewidth=0.3, hatch="////")
        for (lo, hi), col in zip(zip(bins[:-1], bins[1:]), viz.SEQ_STEPS):
            part = m[(m["records"] >= lo) & (m["records"] < hi)]
            if len(part):
                part.plot(ax=ax, color=col, edgecolor=viz.SURFACE, linewidth=0.3)
        lau.dissolve("DistrictCode").boundary.plot(ax=ax, color="#4d4d4d", linewidth=0.6)
        ax.set_axis_off()
        handles = [Patch(facecolor=viz.NEUTRAL_LIGHT, edgecolor="#bdbdbd", hatch="////", label=f"0 ({int((m['records'] == 0).sum())})")]
        handles += [Patch(facecolor=c, label=f"{n} ({int(((m['records'] >= lo) & (m['records'] < hi)).sum())})") for (lo, hi), c, n in zip(zip(bins[:-1], bins[1:]), viz.SEQ_STEPS, names)]
        ax.legend(handles=handles, title="записи в общината\n(в скоби: брой общини)", loc="center left", bbox_to_anchor=(0.97, 0.5), fontsize=8, title_fontsize=8)
        viz.titled(fig, "Q2/Q4. Регистърни записи по общини", f"Брой вписани записи по община на седалището към {latest_label}; щрихованите общини нямат вписан запис",
                   "Граници: НСИ, общини към 31.12.2024 (v2024.1), по данни на АГКК. Нула = няма седалище на вписан клуб, не „няма спорт“. Неизвестна община: 0 записа.",
                   source=viz.SOURCE + " Граници © НСИ.", top=0.99)
        viz.save(fig, FIGURES_DIR / "q2_municipality_map.png")
    except Exception as exc:  # the map is optional: document the blocker instead of failing the analysis
        geo_check = [("boundary_processing_failed", f"{type(exc).__name__}: {exc}")]
    pd.DataFrame(geo_check, columns=["check", "value"]).to_csv(TABLES_DIR / "geo_boundary_check.csv", index=False)

    # =============== Q11: anomalies linked to publication / schema ===============
    man = pd.read_csv(TABLES_DIR / "resource_manifest.csv", dtype=str)
    cov = pd.read_csv(TABLES_DIR / "month_coverage.csv")
    missing_months = cov[~cov["has_active_snapshot"]]["month"].tolist()
    gap_run = [m for m in missing_months if "2022-05" <= m <= "2024-12"]
    ddq = R["deletion_date_quality"].value_counts()
    big = trans[trans["to_label"] == "2025-11-20"].iloc[0]
    gapt = trans[trans["to_label"] == "2025-01"].iloc[0]
    raw_spikes = trans.sort_values("raw_text_changed_only", ascending=False).head(3)
    an = [
        ("AN01", "publication", "2019-07/2019-08", "Двата ресурса са байтово идентични (еднакъв SHA-256)", "86 реда и в двете", "Повторно качен файл или липса на промени; не е ново състояние."),
        ("AN02", "publication", "2019-07 … 2021-10", f"{int((man['published_at'].fillna('').str.startswith('2021-11-26')).sum())} ресурса са качени на 26.11.2021 в рамките на ~35 минути", "published_at", "Ретроспективно качване; датата на публикуване не носи информация за периода, ползва се само заглавието."),
        ("AN03", "coverage", "2020-11", "Липсва версия на основния регистър за 11.2020", "month_coverage.csv", "Пропуснато издание; преходът 10.2020→12.2020 обхваща 2 месеца."),
        ("AN04", "coverage", "2022-05 … 2024-12", f"{len(gap_run)} поредни месеца без нито една версия", f"преход 04.2022→01.2025: +{int(gapt['appeared'])} / −{int(gapt['disappeared'])}", "Спряно публикуване или изтрити ресурси (версия на набора „95“ при 60 ресурса); не е признак за липса на събития."),
        ("AN05", "mislabel", "2025-04-23", "Ресурс 83954 „Заличени … към 23.04.2025“ съдържа основния регистър (17 колони, 4257 реда)", "resource_manifest.csv: status=quarantined", "Грешно качен файл; за тази дата няма списък на заличените."),
        ("AN06", "schema", "2019-07 … 2022-04", "Двоен BOM в първата заглавна клетка; 16 колони (без телефон); дати ДД.ММ.ГГГГ", "schema_history.csv: A1", "Различен инструмент за експорт."),
        ("AN07", "schema", "2025-01", "Единствена версия с дати във формат ДД-ММ-ГГ (двуцифрена година)", "schema_history.csv: A2/D3", "Експорт с локален формат; редът ден-месец е проверен спрямо 02.2025."),
        ("AN08", "schema", "2021-10 … 2022-01", "В списъка на заличените колоната се казва „Председател“ вместо „Представителство“", "schema_history.csv: D1", "Преименуване без промяна на позицията."),
        ("AN09", "content", "2025-08-21 → 2025-11-20", f"Скок: +{int(big['appeared'])} появили се / −{int(big['disappeared'])} изчезнали, от които {int(big['appeared_legal_entity_seen_before'])} появили се са ЮЛ, наблюдавани и преди", "snapshot_transitions.csv", "Преномериране на клубове при нов лиценз на федерация (шахмат 196→402), не реални нови клубове."),
        ("AN10", "content", latest_label, f"{int(ddq.get('equals_registration_date', 0))} записа за заличаване (префикс 401) имат „дата на заличаване“, равна на датата на регистриране", "deletion_date_quality.csv", "Грешка при попълване; реалното заличаване е между 18.06.2026 и 25.09.2026."),
        ("AN11", "content", "2025-08-21 … 2026-06-18", f"{int(ddq.get('sequential_autofill_suspect', 0))} заличавания (префикс 194) с последователни дати 20.06–01.07.2025; по-късно премахнати от списъка и отново в основния регистър", "deletion_date_quality.csv", "Автоматично попълване на дати в електронна таблица; заличаването е отменено/коригирано."),
        ("AN12", "content", "2020-08 → 2020-10", f"Масова промяна само на текста в „Приет за член в СФ“ ({int(raw_spikes.iloc[0]['raw_text_changed_only'])} и {int(raw_spikes.iloc[1]['raw_text_changed_only'])} записа) без промяна в каноничните полета", "snapshot_transitions.csv: raw_text_changed_only", "Преформатиране на свободен текст, не реална промяна."),
        ("AN13", "content", "2026-02-10 → 2026-05-04", "Категорията „тенис“ е преименувана на „тенис, падел, пикълбол“ за всички записи с префикс 160", "sport_mapping.csv", "Разширен обхват на лиценза; нормализира се към последното наименование."),
        ("AN14", "source", "2026-12-07", "Повторна заявка за ресурс 83954 върна HTML страница (HTTP 200) вместо CSV; текущият архив ЕКАТТЕ на НСИ съдържа 1 населено място вместо 5256", "карантина в data/raw/private", "Временни проблеми при източниците; валидирането ги спира."),
    ]
    pd.DataFrame(an, columns=["anomaly_id", "type", "period", "observation", "evidence", "likely_explanation"]).to_csv(TABLES_DIR / "q11_anomalies.csv", index=False)
    finding("F13", "Q11", f"Най-големите скокове в серията съвпадат с особености на публикуването, а не с реална динамика: {len(gap_run)}-месечна липса на версии (05.2022–12.2024), "
            f"ретроспективно качени версии, преномериране при нов лиценз на федерация ({int(big['appeared_legal_entity_seen_before'])} от {int(big['appeared'])} „нови“ записа към 20.11.2025 са вече познати ЮЛ) и {int(ddq.get('equals_registration_date', 0)) + int(ddq.get('sequential_autofill_suspect', 0))} заличавания с ненадеждна дата.",
            "q11_missing_months_gap", len(gap_run), "месеца без версия", "2022-05 → 2024-12", "reports/tables/q11_anomalies.csv; reports/tables/month_coverage.csv", "high",
            "Причините за липсите не са документирани от издателя; обясненията са вероятни, не потвърдени.", "Методологична страница и маркиране на несравними периоди в графиките.")

    # =============== sensitivity checks ===============
    sens = []
    sens.append(("unit: records vs legal entities", "national total latest", len(L), int(L["legal_entity_id"].nunique()), "difference = entities with two registrations + records without entity"))
    stated = L["district"].map(lambda v: {"София-град": "SOF", "София-област": "SFO"}.get(v)).fillna(L["district"].map({v: k for k, v in dname.items()}))
    sens.append(("geography: stated vs normalised district", "records whose district differs (latest)", int((stated != L["district_code"]).sum()), len(L), "normalised district follows settlement+municipality"))
    sens.append(("geography: stated vs normalised district", "records whose district differs (all snapshots)", int(A["geo_flags"].str.contains("district_corrected").sum()), len(A), ""))
    ne = pd.read_csv(TABLES_DIR / "normalization_effect.csv").iloc[-1]
    sens.append(("sport: raw vs canonical labels", "distinct categories latest", int(ne["sport_distinct_raw"]), int(ne["sport_distinct_canonical"]), "identical in the latest snapshot"))
    n_all_raw, n_all_can = int(A.loc[A["sport"] != "", "sport"].nunique()), int(A["sport_canonical"].nunique())
    sens.append(("sport: raw vs canonical labels", "distinct categories over all snapshots", n_all_raw, n_all_can, "relabelled categories merged"))
    top_raw = L["sport"].value_counts().index[0]
    sens.append(("sport: raw vs canonical labels", "top category latest", top_raw, L["sport_canonical"].value_counts().index[0], ""))
    ent_d = L.groupby("district_code")["legal_entity_id"].nunique()
    sens.append(("unit: records vs legal entities", "sum of district-level distinct entities vs national distinct", int(ent_d.sum()), int(L["legal_entity_id"].nunique()), "sum may exceed national distinct if an entity has seats in several districts"))
    rank_rec = dl.set_index("district_code")["records"].rank(ascending=False)
    rank_ent = ent_d.rank(ascending=False)
    sens.append(("unit: records vs legal entities", "districts whose rank changes", int((rank_rec != rank_ent.reindex(rank_rec.index)).sum()), 28, ""))
    strict = R[R["match_status"] == "confirmed"]
    sens.append(("history: matching rule strictness", "deletion records matched (confirmed only vs confirmed+probable)", len(strict), int(R["match_status"].isin(["confirmed", "probable"]).sum()), f"of {len(R)} records"))
    pd.DataFrame(sens, columns=["dimension", "metric", "value_a", "value_b", "note"]).to_csv(TABLES_DIR / "sensitivity_checks.csv", index=False)

    # =============== outputs ===============
    pd.DataFrame(findings).to_csv(TABLES_DIR / "findings.csv", index=False)
    metrics.update({"latest_label": latest_label, "n_active_snapshots": len(a_snaps), "missing_months": missing_months,
                    "municipalities_total": len(mun_ref), "unknown_municipality_latest": unknown_mun,
                    "districts_growth": grew, "districts_decline": fell,
                    "benefit_latest": {k: int(v) for k, v in bl.items()}})
    (TABLES_DIR / "key_metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"analyze: {len(findings)} findings, figures={len(list(FIGURES_DIR.glob('q*.png')))}, latest={latest_label}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
