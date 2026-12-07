#!/usr/bin/env python3
"""Run the offline pipeline twice on the same cached inputs and compare every output table and figure.

Writes reports/tables/reproducibility_check.csv. Timestamps live only in run_metadata.json and
public_export_check.csv, which are excluded from the comparison by design.
"""
import hashlib
import subprocess
import sys
from pathlib import Path

import pandas as pd

import _bootstrap  # noqa: F401
from sportatlas.common import FIGURES_DIR, PUBLIC_DIR, TABLES_DIR

EXCLUDE = {"run_metadata.json", "public_export_check.csv", "reproducibility_check.csv"}


def snapshot() -> dict:
    out = {}
    for base in (TABLES_DIR, PUBLIC_DIR, FIGURES_DIR):
        for p in sorted(base.glob("*")):
            if p.is_file() and p.name not in EXCLUDE:
                out[f"{base.name}/{p.name}"] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def main() -> int:
    cmd = [sys.executable, str(Path(__file__).parent / "run_all.py"), "--with-population"]
    runs = []
    for _ in range(2):
        rc = subprocess.run(cmd, capture_output=True, text=True).returncode
        if rc != 0:
            print("pipeline failed; reproducibility not verified")
            return rc
        runs.append(snapshot())
    names = sorted(set(runs[0]) | set(runs[1]))
    df = pd.DataFrame({"artefact": names, "identical": [runs[0].get(n) == runs[1].get(n) for n in names],
                       "sha256_run2": [runs[1].get(n) for n in names]})
    df.to_csv(TABLES_DIR / "reproducibility_check.csv", index=False)
    diff = df[~df["identical"]]
    print(f"reproducibility: {len(df)} artefacts compared, {len(diff)} differ")
    if len(diff):
        print(diff["artefact"].to_string(index=False))
    return 0 if diff.empty else 1


if __name__ == "__main__":
    raise SystemExit(main())
