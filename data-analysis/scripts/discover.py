#!/usr/bin/env python3
"""Discover all resources of the sports clubs dataset through the production API (network).

Writes the raw API responses and an inventory to data/raw/private/egov/ (not committed).
No resource content is downloaded here; see fetch.py.
"""
import argparse

import _bootstrap  # noqa: F401
from sportatlas.common import EGOV_RAW, atomic_write_json, ensure_dirs, load_config, utc_now_iso
from sportatlas.portal import EgovTransport
from sportatlas.sync import TransportError, check_listing


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--skip-metadata", action="store_true", help="do not call getResourceMetadata per resource")
    args = ap.parse_args(argv)
    ensure_dirs()
    cfg = load_config()
    transport = EgovTransport(cfg, api_cache_dir=EGOV_RAW / "api")
    out = {"discovered_at": utc_now_iso(), "dataset_uri": cfg["egov"]["dataset_uri"], "errors": []}
    try:
        details = transport.dataset_details()
        out["dataset"] = details
        try:
            out["terms_of_use"] = transport.terms_of_use(details["terms_of_use_id"])
        except TransportError as exc:
            out["errors"].append(f"terms_of_use: {exc}")
        resources, total = transport.list_resources()
        out["total_records_reported"] = total
        out["listing_problems"] = check_listing(resources, total)
        out["resources"] = resources
        out["resource_metadata"] = {}
        out["resource_schema"] = {}
        if not args.skip_metadata:
            for res in resources:
                rid = str(res["id"])
                try:
                    out["resource_metadata"][rid] = transport.resource_metadata(res["uri"])
                except TransportError as exc:
                    out["errors"].append(f"metadata {rid}: {exc}")
            # the schema endpoint is probed on the newest resource of each kind only (it returned null)
            for res in resources[:2]:
                try:
                    out["resource_schema"][str(res["id"])] = transport.resource_schema(res["uri"])
                except TransportError as exc:
                    out["errors"].append(f"schema {res['id']}: {exc}")
    except TransportError as exc:
        out["errors"].append(f"fatal: {exc}")
        atomic_write_json(EGOV_RAW / "state" / "discovery_failed.json", out)
        print(f"discover: FAILED ({exc}); previous discovery.json left untouched")
        return 1
    out["request_count"] = len(transport.http.request_log)
    atomic_write_json(EGOV_RAW / "state" / "discovery.json", out)
    print(
        f"discover: {len(out['resources'])} resources (API total={out['total_records_reported']}), "
        f"listing problems={out['listing_problems']}, errors={len(out['errors'])}, "
        f"requests={out['request_count']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
