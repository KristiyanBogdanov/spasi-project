#!/usr/bin/env python3
"""Fetch NSI reference data (EKATTE classifier, archives, boundary files) into the private raw store.

Every download is validated before it is accepted; a truncated classifier file never replaces a
valid cached one. Network is only needed for this script (and discover/fetch); analysis is offline.
"""
import argparse
import json

import _bootstrap  # noqa: F401
from sportatlas.common import NSI_RAW, atomic_write_bytes, atomic_write_json, load_config, sha256_bytes, utc_now_iso
from sportatlas.portal import PoliteSession
from sportatlas.reference import inspect_ekatte_zip, is_7z as _is_7z
from sportatlas.sync import TransportError

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--skip-spatial", action="store_true")
    args = ap.parse_args(argv)
    cfg = load_config()
    http = PoliteSession(cfg["http"])
    manifest_path = NSI_RAW / "reference_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {"items": {}}
    targets = {"ekatte_current": cfg["nsi"]["ekatte_current_json"]}
    for year in cfg["nsi"]["ekatte_archive_years"]:
        targets[f"ekatte_archive_{year}"] = cfg["nsi"]["ekatte_archive_json_template"].format(year=year)
    if not args.skip_spatial:
        for key, url in cfg["nsi"]["spatial_downloads"].items():
            targets[f"spatial_{key}"] = url
    for key, url in targets.items():
        entry = {"url": url, "retrieved_at": utc_now_iso()}
        try:
            resp = http.request("GET", url)
        except TransportError as exc:
            entry.update({"status": "failed", "error": str(exc)})
            manifest["items"].setdefault(key, {}).update({"last_attempt": entry})
            print(f"{key}: FAILED {exc}")
            continue
        body = resp.content
        entry.update(
            {
                "http_status": resp.status_code,
                "content_type": resp.headers.get("Content-Type", ""),
                "content_disposition": resp.headers.get("Content-Disposition", ""),
                "bytes": len(body),
                "sha256": sha256_bytes(body),
            }
        )
        if key.startswith("ekatte"):
            check = inspect_ekatte_zip(body) if resp.status_code == 200 else {"valid": False, "problems": ["http"]}
            entry["check"] = check
            ext = "zip"
        else:
            is_7z = _is_7z(body)
            entry["check"] = {"valid": resp.status_code == 200 and is_7z, "problems": [] if is_7z else ["not_7z"]}
            ext = "7z"
        if entry["check"]["valid"]:
            atomic_write_bytes(NSI_RAW / f"{key}.{ext}", body)
            entry["status"] = "accepted"
            manifest["items"][key] = {"accepted": entry, "last_attempt": entry}
        else:
            # keep the invalid payload aside for evidence, never overwrite an accepted file
            atomic_write_bytes(NSI_RAW / "quarantine" / f"{key}.{ext}", body)
            entry["status"] = "quarantined"
            manifest["items"].setdefault(key, {})["last_attempt"] = entry
        print(f"{key}: {entry['status']} bytes={entry['bytes']} problems={entry['check']['problems']}")
    atomic_write_json(manifest_path, manifest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
