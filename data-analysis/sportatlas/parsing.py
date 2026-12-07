"""Lossless reading of registry CSV files and the inventory of available snapshots."""
from __future__ import annotations

import csv
import io
import json
import os
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from .common import EGOV_RAW, LOCAL_REF_RAW, load_config, sha256_file
from .titles import ACTIVE, DELETED, parse_title
from .validation import clean_header_cell, decode_bytes

# original header -> canonical name (all observed header variants, 2019-2026)
CANONICAL = {
    "Регистрационен № на СК": "registration_no",
    "Дата на регистриране": "registration_date",
    "Наименование на СК": "club_name",
    "Седалище": "seat",
    "Община": "municipality",
    "наименование на област": "district",
    "Адрес": "address",
    "Частна/обществена полза": "benefit_type",
    "ЕИК": "eik",
    "Приет за член в СФ": "federation_admission",
    "Телефон, GSM за контакти": "phone",
    "e-mail": "email",
    "Наименование": "federation_name",
    "Член на ОСК №": "osk_membership",
    "Представителство": "representation",
    "Председател": "representation",  # deleted lists 10.2021-01.2022 used this header
    "Спорт/сходни спортове": "sport",
    "Удостоверение №": "certificate_no",
    "Дата заличаване": "deletion_date",
    "Мотиви заличаване": "deletion_reason",
}
ACTIVE_CANONICAL = [
    "registration_no", "registration_date", "club_name", "seat", "municipality", "district", "address",
    "benefit_type", "eik", "federation_admission", "phone", "email", "federation_name", "osk_membership",
    "representation", "sport", "certificate_no",
]
DELETED_CANONICAL = [
    "registration_no", "deletion_date", "deletion_reason", "club_name", "seat", "sport", "representation",
]

_WS = re.compile(r"\s+")


def clean_text(value: str) -> str:
    """NFC-normalise, convert NBSP/newlines/tabs to spaces, collapse runs and trim. Case is preserved."""
    if value is None:
        return ""
    return _WS.sub(" ", unicodedata.normalize("NFC", value).replace(" ", " ")).strip()


@dataclass
class ParsedFile:
    df: pd.DataFrame  # all columns are str; '' means empty; includes row_no (1-based data record index)
    header_raw: list[str]
    header: list[str]
    encoding: str
    has_bom: bool
    extra_bom_in_header: bool
    line_terminator: str
    physical_lines: int
    records_total: int  # data records returned by the CSV parser (header excluded)
    blank_records: int
    wrong_width_records: int
    multiline_records: int
    quarantined: list[dict] = field(default_factory=list)  # records excluded from df, with reason
    unknown_columns: list[str] = field(default_factory=list)


def parse_csv_bytes(data: bytes) -> ParsedFile:
    text, enc, bom = decode_bytes(data)
    crlf = text.count("\r\n")
    lf = text.count("\n")
    terminator = "CRLF" if crlf and crlf == lf else ("LF" if not crlf else "mixed")
    physical_lines = len(text.splitlines())
    rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=",", quotechar='"', strict=True))
    header_raw = rows[0] if rows else []
    header = [clean_header_cell(h) for h in header_raw]
    width = len(header)
    good, quarantined = [], []
    blank = wrong = multiline = 0
    for i, row in enumerate(rows[1:], start=1):
        if all((c or "").strip() == "" for c in row):
            blank += 1
            quarantined.append({"row_no": i, "reason": "blank_record", "n_fields": len(row)})
            continue
        if len(row) != width:
            wrong += 1
            quarantined.append({"row_no": i, "reason": "wrong_field_count", "n_fields": len(row)})
            continue
        if any("\n" in c or "\r" in c for c in row):
            multiline += 1
        good.append([str(i)] + row)
    df = pd.DataFrame(good, columns=["row_no"] + header, dtype=str)
    return ParsedFile(
        df=df,
        header_raw=header_raw,
        header=header,
        encoding=enc,
        has_bom=bom,
        extra_bom_in_header=any("﻿" in h for h in header_raw),
        line_terminator=terminator,
        physical_lines=physical_lines,
        records_total=max(len(rows) - 1, 0),
        blank_records=blank,
        wrong_width_records=wrong,
        multiline_records=multiline,
        quarantined=quarantined,
        unknown_columns=[h for h in header if h not in CANONICAL],
    )


def to_canonical(parsed: ParsedFile, resource_type: str) -> pd.DataFrame:
    """Rename to canonical names; add missing canonical columns as <NA> (= field not in this schema)."""
    df = parsed.df.rename(columns={h: CANONICAL[h] for h in parsed.header if h in CANONICAL})
    wanted = ACTIVE_CANONICAL if resource_type == ACTIVE else DELETED_CANONICAL
    for col in wanted:
        if col not in df.columns:
            df[col] = pd.NA
    return df[["row_no"] + wanted + [c for c in df.columns if c not in wanted and c != "row_no"]]


def _pinned_versions() -> dict[str, str] | None:
    """Optional pin of the exact content versions to analyse (resource_id -> sha256).

    Set ``SPORTATLAS_PIN_MANIFEST`` to a JSON file ``{"resources": [{"resource_id", "sha256"}]}``.
    Resources outside the pin are ignored and the pinned content version is used even when a newer
    one exists, so a past analysis can be rebuilt on exactly the same inputs.
    """
    path = os.environ.get("SPORTATLAS_PIN_MANIFEST")
    if not path:
        return None
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {str(r["resource_id"]): r["sha256"] for r in data["resources"]}


def load_inventory() -> list[dict]:
    """All known resources (downloaded or not) plus the local reference files, in a uniform shape.

    ``SPORTATLAS_SKIP_LOCAL_REFERENCE=1`` leaves the locally provided reference files out (the product
    pipeline uses portal resources only, so that every machine builds from the same inputs).
    """
    cfg = load_config()
    pin = _pinned_versions()
    skip_local = os.environ.get("SPORTATLAS_SKIP_LOCAL_REFERENCE") == "1"
    items: list[dict] = []
    disc_path = EGOV_RAW / "state" / "discovery.json"
    state_path = EGOV_RAW / "state" / "sync_state.json"
    disc = json.loads(disc_path.read_text(encoding="utf-8")) if disc_path.exists() else {"resources": []}
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {"resources": {}}
    license_name = (disc.get("terms_of_use") or {}).get("name", "")
    for res in disc.get("resources", []):
        rid = str(res["id"])
        info = parse_title(res.get("name", ""))
        st = state["resources"].get(rid, {})
        versions = st.get("versions", [])
        if pin is not None:
            if rid not in pin:
                continue
            versions = [v for v in versions if v["sha256"] == pin[rid]]
        meta = (disc.get("resource_metadata") or {}).get(rid, {})
        base = {
            "source": "data.egov.bg",
            "dataset_id": disc.get("dataset_uri", cfg["egov"]["dataset_uri"]),
            "resource_id": rid,
            "resource_uri": res["uri"],
            "title": res.get("name", ""),
            "type": info.resource_type,
            "snapshot_label": info.snapshot_label,
            "snapshot_precision": info.precision,
            "snapshot_sort_date": info.sort_date.isoformat() if info.sort_date else None,
            "source_of_date": "title" if info.snapshot_label else None,
            "title_issues": "|".join(info.issues),
            "published_at": res.get("created_at"),
            "modified_at": res.get("updated_at"),
            "portal_resource_version": res.get("version"),
            "portal_versions_list": "|".join(meta.get("versions_list", []) or []),
            "declared_format": res.get("file_format"),
            "license": license_name,
            "download_url": cfg["egov"]["download_url_template"].format(uri=res["uri"]),
        }
        if not versions:
            err = (st.get("last_error") or {})
            items.append({**base, "status": "quarantined" if err else "not_downloaded", "error": err.get("error", ""),
                          "sha256": err.get("sha256"), "path": None, "content_version": 0})
            continue
        for n, v in enumerate(versions, start=1):
            path = EGOV_RAW / "resources" / rid / f"{v['sha256'][:16]}.csv"
            items.append({**base, "status": "accepted", "error": "", "sha256": v["sha256"], "bytes": v["bytes"],
                          "n_rows_at_fetch": v["n_rows"], "retrieved_at": v["retrieved_at"],
                          "http_status": v.get("http_status"), "content_type": v.get("content_type"),
                          "last_modified_header": v.get("last_modified_header"),
                          "duplicate_of": v.get("duplicate_of"), "path": str(path), "content_version": n,
                          "is_latest_content": n == len(versions)})
    local_manifest = LOCAL_REF_RAW / "local_manifest.json"
    if local_manifest.exists() and not skip_local and pin is None:
        lm = json.loads(local_manifest.read_text(encoding="utf-8"))
        for f in lm["files"]:
            rtype = ACTIVE if f["kind"] == "active" else DELETED
            info = parse_title(f["expected_name"].removesuffix(".csv"))
            items.append({
                "source": "local_reference", "dataset_id": "", "resource_id": f"local_{f['kind']}",
                "resource_uri": "", "title": f["expected_name"], "type": rtype,
                "snapshot_label": info.snapshot_label, "snapshot_precision": info.precision,
                "snapshot_sort_date": info.sort_date.isoformat() if info.sort_date else None,
                "source_of_date": "file_name", "title_issues": "", "published_at": None, "modified_at": None,
                "declared_format": "CSV", "license": "", "download_url": "",
                "status": "accepted" if f.get("found") else "missing", "error": "" if f.get("found") else "file_not_found",
                "sha256": f.get("sha256"), "bytes": f.get("bytes"), "retrieved_at": lm["registered_at"],
                "path": str(LOCAL_REF_RAW / f["expected_name"]) if f.get("found") else None,
                "content_version": 1, "is_latest_content": True,
            })
    return items


def analysis_snapshots(inventory: list[dict]) -> list[dict]:
    """Snapshots used for the time series.

    Rules (documented in coverage_report.md):
      * only accepted payloads whose content matches their declared type;
      * the latest content version of each portal resource;
      * a local reference file whose SHA-256 equals a portal resource is the same content and is
        not counted twice; it is used only when the portal copy is unavailable;
      * byte-identical files published under different snapshot labels stay separate observations
        (flagged ``identical_to``), because the label asserts a different 'as of' period.
    """
    portal = [i for i in inventory if i["source"] == "data.egov.bg" and i["status"] == "accepted" and i.get("is_latest_content")]
    portal_hashes = {i["sha256"] for i in portal}
    chosen = list(portal)
    for i in inventory:
        if i["source"] == "local_reference" and i["status"] == "accepted" and i["sha256"] not in portal_hashes:
            if not any(p["type"] == i["type"] and p["snapshot_label"] == i["snapshot_label"] for p in portal):
                chosen.append(i)
    chosen = [c for c in chosen if c["type"] in (ACTIVE, DELETED) and c["snapshot_label"]]
    chosen.sort(key=lambda c: (c["type"], c["snapshot_sort_date"], c["resource_id"]))
    first_by_hash: dict[str, str] = {}
    for c in chosen:
        c["snapshot_id"] = ("A_" if c["type"] == ACTIVE else "D_") + c["snapshot_label"]
        c["identical_to"] = first_by_hash.get(c["sha256"])
        first_by_hash.setdefault(c["sha256"], c["snapshot_id"])
    return chosen


def read_snapshot(item: dict) -> tuple[ParsedFile, pd.DataFrame]:
    parsed = parse_csv_bytes(Path(item["path"]).read_bytes())
    df = to_canonical(parsed, item["type"])
    df.insert(0, "snapshot_id", item["snapshot_id"])
    df.insert(1, "snapshot_row_id", item["resource_id"] + ":" + df["row_no"])
    return parsed, df
