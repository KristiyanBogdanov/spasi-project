#!/usr/bin/env python3
"""Offline step 5: build data/public (approved aggregated tables) and scan all public artefacts.

Scans reports/*.md, reports/tables, data/public, README, config and tests for personal/entity-level
data, using patterns and the exact sensitive values found in the private raw files.
Exit code 1 if anything is found. Findings never echo the sensitive value.
"""
import shutil
import subprocess
from pathlib import Path

import pandas as pd

import _bootstrap  # noqa: F401
from sportatlas.common import (PROCESSED_PRIVATE, PUBLIC_DIR, REPORTS_DIR, ROOT, TABLES_DIR, ensure_dirs,
                               sha256_file, utc_now_iso)
from sportatlas.parsing import analysis_snapshots, load_inventory, parse_csv_bytes
from sportatlas.privacy import build_sensitive_index, load_policy, scan_paths


def main() -> int:
    ensure_dirs()
    policy = load_policy()
    # ---- public export: copy only allow-listed aggregated tables ----
    for old in PUBLIC_DIR.glob("*.csv"):
        old.unlink()
    rows = []
    for name in policy["public_tables"]:
        src = TABLES_DIR / name
        if not src.exists():
            rows.append({"file": name, "status": "missing_in_reports_tables"})
            continue
        shutil.copyfile(src, PUBLIC_DIR / name)
        rows.append({"file": name, "status": "exported", "sha256": sha256_file(src), "rows": sum(1 for _ in open(src, encoding="utf-8")) - 1,
                     "source": "data.egov.bg sports clubs registry (CC0) + EKATTE codes/names (NSI, attribution required)",
                     "policy_version": policy["policy_version"]})
    pd.DataFrame(rows).to_csv(PUBLIC_DIR / "public_manifest.csv", index=False)

    # ---- sensitive value index from the raw private files (never written anywhere) ----
    frames = []
    try:
        for item in analysis_snapshots(load_inventory()):
            frames.append(parse_csv_bytes(Path(item["path"]).read_bytes()).df)
    except FileNotFoundError:
        pass
    index = build_sensitive_index(frames) if frames else None

    targets = [p for p in REPORTS_DIR.rglob("*") if p.is_file() and "private" not in p.relative_to(REPORTS_DIR).parts]
    targets += [p for p in PUBLIC_DIR.rglob("*") if p.is_file()]
    targets += [p for p in (ROOT / "config").rglob("*") if p.is_file()]
    targets += [p for p in (ROOT / "tests").rglob("*") if p.is_file() and p.suffix in (".py", ".csv", ".json")]
    targets += [ROOT / "README.md"] if (ROOT / "README.md").exists() else []
    findings = scan_paths(sorted(set(targets)), index)
    # config/export_policy.json legitimately lists the forbidden column names
    findings = [f for f in findings if not (f["kind"] == "forbidden_column" and "config" in Path(f["file"]).parts)]

    # ---- git: nothing private may be tracked or un-ignored ----
    git_problems = []
    try:
        repo = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True).stdout.strip()
        listed = subprocess.run(["git", "-C", repo, "ls-files", "--cached", "--others", "--exclude-standard"], capture_output=True, text=True, check=True).stdout.splitlines()
        for f in listed:
            parts = Path(f).parts
            if ("raw" in parts and "data" in parts) or "private" in parts:
                git_problems.append(f)
    except (subprocess.CalledProcessError, FileNotFoundError):
        git_problems.append("git check could not run")
    out = pd.DataFrame(findings, columns=["file", "kind", "line", "column"])
    out["file"] = out["file"].map(lambda p: str(Path(p).relative_to(ROOT)))
    summary = pd.DataFrame([
        {"check": "files_scanned", "value": len(set(targets)), "passed": True},
        {"check": "sensitive_value_index_available", "value": bool(index), "passed": bool(index)},
        {"check": "distinct_sensitive_values_indexed", "value": sum(len(v) for v in index.values()) if index else 0, "passed": True},
        {"check": "findings_in_public_artefacts", "value": len(out), "passed": len(out) == 0},
        {"check": "private_paths_visible_to_git", "value": len(git_problems), "passed": len(git_problems) == 0},
        {"check": "public_tables_exported", "value": sum(r["status"] == "exported" for r in rows), "passed": all(r["status"] == "exported" for r in rows)},
    ])
    summary["checked_at"] = utc_now_iso()
    summary.to_csv(TABLES_DIR / "public_export_check.csv", index=False)
    out.to_csv(TABLES_DIR / "public_export_findings.csv", index=False)
    print(f"check_public: scanned={len(set(targets))} findings={len(out)} git_problems={len(git_problems)} "
          f"exported={sum(r['status'] == 'exported' for r in rows)}/{len(rows)}")
    if len(out):
        print(out.groupby(["file", "kind"]).size().to_string())
    for g in git_problems[:10]:
        print("git-visible private path:", g)
    return 1 if (len(out) or git_problems) else 0


if __name__ == "__main__":
    raise SystemExit(main())
