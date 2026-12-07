#!/usr/bin/env python3
"""Run the whole analysis on the cached inputs, WITHOUT network access.

  python scripts/run_all.py                    core analysis (profile -> normalize -> history -> analyze -> check)
  python scripts/run_all.py --with-population  additionally run the optional NSI module on its cached workbook

To refresh the cache (network): discover.py, fetch.py, fetch_reference.py, population.py --fetch.
"""
import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

import _bootstrap  # noqa: F401
from sportatlas import __version__
from sportatlas.common import PROCESSED_PRIVATE, ROOT, TABLES_DIR, utc_now_iso

VOLATILE = {"run_metadata.json", "public_export_check.csv", "reproducibility_check.csv"}  # contain timestamps by design


def digest_outputs() -> dict:
    files = sorted(p for p in TABLES_DIR.glob("*") if p.is_file() and p.name not in VOLATILE)
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--with-population", action="store_true")
    args = ap.parse_args(argv)
    steps = ["profile.py", "normalize.py", "history.py", "analyze.py"]
    if args.with_population:
        steps.append("population.py")
    steps.append("check_public.py")
    timings, status = {}, 0
    for step in steps:
        t0 = time.time()
        rc = subprocess.run([sys.executable, str(Path(__file__).parent / step)]).returncode
        timings[step] = round(time.time() - t0, 1)
        if rc != 0:
            print(f"run_all: step {step} exited with {rc}")
            status = rc
            if step != "check_public.py":
                break
    try:
        commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    except FileNotFoundError:
        commit = ""
    snaps = (PROCESSED_PRIVATE / "snapshots.csv")
    inputs = hashlib.sha256(snaps.read_bytes()).hexdigest() if snaps.exists() else None
    outputs = digest_outputs()
    meta = {"finished_at": utc_now_iso(), "code_version": __version__, "git_commit": commit, "python": sys.version.split()[0],
            "steps": timings, "with_population": args.with_population, "exit_status": status,
            "input_snapshot_index_sha256": inputs,
            "outputs_digest": hashlib.sha256(json.dumps(outputs, sort_keys=True).encode()).hexdigest(), "n_output_tables": len(outputs)}
    (TABLES_DIR / "run_metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"run_all: status={status} tables={len(outputs)} outputs_digest={meta['outputs_digest'][:16]} timings={timings}")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
