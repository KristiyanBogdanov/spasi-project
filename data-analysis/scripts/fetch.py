#!/usr/bin/env python3
"""Fetch resource files into the private raw store (network), idempotently.

Modes:
  incremental (default)  download only new resources or resources whose metadata changed
  backfill               download every resource that has no valid version yet
  recheck                re-download everything and compare hashes (detects silent edits)

Options:
  --local-input DIR      also register the locally provided reference CSV files (no network)
  --cross-check-api      additionally call getResourceData and compare row counts with the CSV
  --offline              skip the network part (useful with --local-input)
"""
import argparse
import json
import shutil
from pathlib import Path

import _bootstrap  # noqa: F401
from sportatlas.common import (
    EGOV_RAW,
    LOCAL_REF_RAW,
    atomic_write_json,
    ensure_dirs,
    load_config,
    sha256_file,
    utc_now_iso,
)
from sportatlas.portal import EgovTransport
from sportatlas.sync import QuarantineReplayTransport, Store, TransportError, run_sync


def register_local(input_dir: Path, cfg: dict) -> None:
    LOCAL_REF_RAW.mkdir(parents=True, exist_ok=True)
    manifest = {"registered_at": utc_now_iso(), "files": []}
    for kind in ("active", "deleted"):
        name = cfg["local_reference"][kind]
        src = input_dir / name
        entry = {"kind": kind, "expected_name": name, "found": src.exists()}
        if src.exists():
            dst = LOCAL_REF_RAW / name
            if not dst.exists() or sha256_file(dst) != sha256_file(src):
                shutil.copyfile(src, dst)
            entry.update({"sha256": sha256_file(dst), "bytes": dst.stat().st_size})
        manifest["files"].append(entry)
        print(f"local reference [{kind}]: {'registered' if src.exists() else 'MISSING: ' + name}")
    atomic_write_json(LOCAL_REF_RAW / "local_manifest.json", manifest)


def cross_check_api(transport: EgovTransport, store: Store) -> None:
    """Compare row counts returned by getResourceData with the downloaded CSV files."""
    state = store.load_state()
    out_path = EGOV_RAW / "state" / "api_crosscheck.json"
    done = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else {}
    for rid, res in sorted(state["resources"].items(), key=lambda kv: int(kv[0])):
        if not res.get("versions"):
            continue
        sha = res["versions"][-1]["sha256"]
        if done.get(rid, {}).get("csv_sha256") == sha:
            continue
        try:
            rows = transport.resource_data(res["uri"])
            done[rid] = {
                "csv_sha256": sha,
                "csv_rows": res["versions"][-1]["n_rows"],
                "api_rows_incl_header": len(rows),
                "api_header": rows[0] if rows else None,
                "checked_at": utc_now_iso(),
            }
        except TransportError as exc:
            done[rid] = {"csv_sha256": None, "error": str(exc), "checked_at": utc_now_iso()}
        atomic_write_json(out_path, done)
    mism = [
        r
        for r, v in done.items()
        if v.get("api_rows_incl_header") is not None and v["api_rows_incl_header"] - 1 != v["csv_rows"]
    ]
    print(f"api cross-check: {len(done)} resources compared, row-count mismatches: {len(mism)}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mode", choices=["incremental", "backfill", "recheck"], default="incremental")
    ap.add_argument("--local-input", type=Path)
    ap.add_argument("--cross-check-api", action="store_true")
    ap.add_argument("--offline", action="store_true")
    ap.add_argument(
        "--replay-quarantine",
        action="store_true",
        help="re-validate quarantined payloads with the current rules, without contacting the source",
    )
    args = ap.parse_args(argv)
    ensure_dirs()
    cfg = load_config()
    if args.local_input:
        register_local(args.local_input, cfg)
    if args.offline and not args.replay_quarantine:
        return 0
    store = Store(EGOV_RAW)
    if args.replay_quarantine:
        disc = json.loads((EGOV_RAW / "state" / "discovery.json").read_text(encoding="utf-8"))
        replay = QuarantineReplayTransport(store, disc["resources"], disc.get("total_records_reported"))
        report = run_sync(replay, store, mode="backfill")
        print(f"replay: new_versions={len(report['new_versions'])} still_quarantined={len(report['quarantined'])} "
              f"no_payload={len(report['failed'])} duplicates={len(report['duplicates'])}")
        return 0
    transport = EgovTransport(cfg)
    report = run_sync(transport, store, mode=args.mode)
    print(
        f"fetch[{args.mode}]: status={report['status']} new_resources={len(report['new_resources'])} "
        f"new_versions={len(report['new_versions'])} unchanged={len(report['unchanged'])} "
        f"skipped={len(report['skipped'])} failed={len(report['failed'])} "
        f"quarantined={len(report['quarantined'])} duplicates={len(report['duplicates'])}"
    )
    if args.cross_check_api:
        cross_check_api(transport, store)
    return 0 if report["status"] == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
