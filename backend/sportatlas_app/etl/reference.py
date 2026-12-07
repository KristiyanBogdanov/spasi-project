"""NSI reference files: EKATTE archives and the LAU/NUTS boundary archives.

Only the URLs from ``config/sources.json`` are ever requested. A cached, valid file is never
downloaded again. A file whose bytes differ from the pinned hash is accepted only when its content is
equivalent (same official codes and hierarchy); different content stops the run for review (SY-09).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ..config import Settings
from .runtime import EtlError, read_json, say, source_config, utc_now, write_json_atomic

EXTRACT_LIMIT_BYTES = 600 * 1024 * 1024


@dataclass
class ReferenceFile:
    key: str
    path: Path
    url: str
    sha256: str
    size_bytes: int
    retrieved_at: str | None
    origin: str  # cached | downloaded
    pin: str  # match | reference_bytes_changed | unpinned
    detail: dict = field(default_factory=dict)


@dataclass
class ReferenceSet:
    files: dict[str, ReferenceFile]
    warnings: list[dict]
    requests: int = 0

    @property
    def ekatte_archives(self) -> list[Path]:
        keys = sorted(k for k in self.files if k.startswith("ekatte_archive_"))
        return [self.files[k].path for k in keys]

    def version_summary(self) -> dict:
        return {k: f.sha256 for k, f in sorted(self.files.items())}


def reference_targets(cfg: dict) -> dict[str, tuple[str, str]]:
    """key -> (url, extension). The current (broken) EKATTE export is excluded; nothing else is ever requested from NSI."""
    nsi = cfg["nsi"]
    targets: dict[str, tuple[str, str]] = {}
    for year in nsi["ekatte_archive_years"]:
        targets[f"ekatte_archive_{year}"] = (nsi["ekatte_archive_json_template"].format(year=year), "zip")
    for key, url in nsi["spatial_downloads"].items():
        targets[f"spatial_{key}"] = (url, "7z")
    return targets


def _safe_extract_gpkg(archive: Path, dest: Path) -> Path:
    """Extract the single GeoPackage of a boundary archive; reject unsafe member paths and huge files."""
    import py7zr

    dest.mkdir(parents=True, exist_ok=True)
    existing = sorted(dest.glob("*.gpkg"))
    if existing:
        return existing[0]
    with py7zr.SevenZipFile(archive, mode="r") as zf:
        members = zf.list()
        total = sum(m.uncompressed for m in members if not m.is_directory)
        if total > EXTRACT_LIMIT_BYTES:
            raise EtlError("reference_archive_too_large", f"{archive.name}: {total} bytes uncompressed")
        wanted = []
        for m in members:
            name = m.filename
            if name.startswith(("/", "\\")) or ".." in Path(name).parts or ":" in name:
                raise EtlError("reference_archive_unsafe_path", f"{archive.name}: unsafe member path")
            if name.lower().endswith(".gpkg"):
                wanted.append(name)
        if len(wanted) != 1:
            raise EtlError("reference_archive_layout", f"{archive.name}: expected one .gpkg, found {len(wanted)}")
        zf.extract(path=dest, targets=wanted)
    out = dest / wanted[0]
    if out.parent != dest:  # flatten a nested folder
        flat = dest / out.name
        out.replace(flat)
        out = flat
    return out


def extracted_gpkg(settings: Settings, ref: ReferenceFile) -> Path:
    return _safe_extract_gpkg(ref.path, settings.work / "reference" / f"{ref.key}_{ref.sha256[:16]}")


def _inspect_spatial(settings: Settings, key: str, path: Path, sha256: str, cfg: dict, expect: dict) -> dict:
    """Read the boundary layer and compare its codes with the expected reference."""
    import pyogrio
    from sportatlas.reference import codes_sha256

    spec = cfg["nsi"]["reference_pins"]["boundaries_reference"]["lau" if "lau" in key else "nuts"]
    gpkg = _safe_extract_gpkg(path, settings.work / "reference" / f"{key}_{sha256[:16]}")
    layers = [str(name) for name in pyogrio.list_layers(gpkg)[:, 0]]
    problems: list[str] = []
    if spec["layer"] not in layers:
        return {"valid": False, "problems": [f"layer_missing:{spec['layer']}"]}
    df = pyogrio.read_dataframe(gpkg, layer=spec["layer"], read_geometry=False)
    if "unit_level" in spec:
        df = df[df["UnitLevel"] == spec["unit_level"]]
    codes = [str(c) for c in df["Identifier"]]
    if len(set(codes)) != len(codes):
        problems.append("duplicate_codes")
    want_hash = expect["municipality_codes_sha256" if "lau" in key else "district_codes_sha256"]
    if codes_sha256(codes) != want_hash:
        problems.append("codes_differ_from_reference")
    if "lau" in key and not all(str(c)[:3] == str(d) for c, d in zip(df["Identifier"], df["DistrictCode"])):
        problems.append("hierarchy_inconsistent")
    return {
        "valid": not problems,
        "problems": problems,
        "features": len(codes),
        "layer": spec["layer"],
        "file": gpkg.name,
        "version": sorted(set(map(str, df.get("VersionId", [])))),
    }


def _expected_codes(settings: Settings, cfg: dict, portal: bool) -> dict:
    """Pinned code hashes for the real source; for fixtures they come from the fixture classifier."""
    pins = cfg["nsi"]["reference_pins"]
    if portal:
        return {k: pins[k] for k in ("district_codes_sha256", "municipality_codes_sha256")}
    from sportatlas.reference import inspect_ekatte_zip

    arch = sorted(settings.nsi_raw.glob("ekatte_archive_*.zip"))
    if not arch:
        raise EtlError("reference_missing", "no EKATTE archive in the fixture cache")
    info = inspect_ekatte_zip(arch[-1].read_bytes(), min_settlements=1, min_municipalities=1)
    return {
        "district_codes_sha256": info["code_hashes"]["ek_obl.json"],
        "municipality_codes_sha256": info["code_hashes"]["ek_obst.json"],
    }


def ensure_reference(settings: Settings, offline: bool, log_tag: str = "reference") -> ReferenceSet:
    """Make every required reference file available and verified. Network only for missing files."""
    from sportatlas.common import atomic_write_bytes, sha256_bytes, sha256_file
    from sportatlas.reference import inspect_ekatte_zip, is_7z

    cfg = source_config(settings)
    portal = settings.bootstrap_source == "portal"
    pins = cfg["nsi"]["reference_pins"]["files"] if portal else {}
    targets = reference_targets(cfg)
    manifest_path = settings.nsi_raw / "reference_manifest.json"
    manifest = read_json(manifest_path, {"items": {}})
    files: dict[str, ReferenceFile] = {}
    warnings: list[dict] = []
    http = None
    requests = 0
    min_s, min_m = (5000, 200) if portal else (1, 1)

    def check_ekatte(body: bytes) -> dict:
        info = inspect_ekatte_zip(body, min_settlements=min_s, min_municipalities=min_m)
        if portal and info["valid"]:
            rp = cfg["nsi"]["reference_pins"]
            if info["code_hashes"].get("ek_obl.json") != rp["district_codes_sha256"]:
                info["problems"].append("district_codes_differ_from_reference")
            if info["code_hashes"].get("ek_obst.json") != rp["municipality_codes_sha256"]:
                info["problems"].append("municipality_codes_differ_from_reference")
            info["valid"] = not info["problems"]
        return info

    # EKATTE first: the boundary check needs the expected codes (from the pins or the fixture classifier)
    ordered = sorted(targets, key=lambda k: (not k.startswith("ekatte"), k))
    expect: dict | None = None
    for key in ordered:
        url, ext = targets[key]
        path = settings.nsi_raw / f"{key}.{ext}"
        origin = "cached"
        body: bytes | None = None
        if not path.exists():
            if offline or not portal:
                raise EtlError(
                    "reference_missing",
                    f"{key} is not in the cache",
                    "run without --offline so the file can be downloaded from NSI",
                )
            if http is None:
                from sportatlas.portal import PoliteSession

                http = PoliteSession(cfg["http"])
            from sportatlas.sync import TransportError

            try:
                resp = http.request("GET", url)
            except TransportError as exc:
                raise EtlError(
                    "reference_source_unavailable",
                    f"{key}: download failed ({exc})",
                    "check the connection to nsi.bg and re-run `docker compose up bootstrap`",
                ) from exc
            requests += 1
            if resp.status_code != 200:
                raise EtlError(
                    "reference_http_error", f"{key}: HTTP {resp.status_code}", "re-run `docker compose up bootstrap` later"
                )
            body = resp.content
            origin = "downloaded"
        sha = sha256_bytes(body) if body is not None else sha256_file(path)
        if key.startswith("ekatte"):
            info = check_ekatte(body if body is not None else path.read_bytes())
        else:
            raw_head = body[:6] if body is not None else path.open("rb").read(6)
            if not is_7z(raw_head):
                info = {"valid": False, "problems": ["not_7z"]}
            else:
                if expect is None:
                    expect = _expected_codes(settings, cfg, portal)
                tmp_path = path
                if body is not None:
                    tmp_path = settings.work / "reference" / f"{key}.candidate.7z"
                    atomic_write_bytes(tmp_path, body)
                info = _inspect_spatial(settings, key, tmp_path, sha, cfg, expect)
                if body is not None:
                    tmp_path.unlink(missing_ok=True)
        if not info["valid"]:
            if body is not None:
                atomic_write_bytes(settings.nsi_raw / "quarantine" / f"{key}.{ext}", body)
            raise EtlError(
                "reference_changed" if any("differ" in p for p in info["problems"]) else "reference_invalid",
                f"{key}: {','.join(info['problems'])}",
                "the NSI reference file is invalid or its content changed; it is never applied silently - "
                "review it and update config/sources.json (reference_pins) before re-running",
            )
        pin = "unpinned"
        if key in pins:
            pin = "match" if pins[key]["sha256"] == sha else "reference_bytes_changed"
            if pin != "match":
                warnings.append({"code": "reference_bytes_changed", "detail": key})
        if body is not None:
            atomic_write_bytes(path, body)
            entry = {
                "url": url,
                "retrieved_at": utc_now(),
                "http_status": 200,
                "bytes": len(body),
                "sha256": sha,
                "status": "accepted",
                "check": {"valid": True, "problems": []},
            }
            manifest["items"][key] = {"accepted": entry, "last_attempt": entry}
            write_json_atomic(manifest_path, manifest)
        accepted = (manifest["items"].get(key) or {}).get("accepted") or {}
        files[key] = ReferenceFile(
            key=key,
            path=path,
            url=url,
            sha256=sha,
            size_bytes=path.stat().st_size,
            retrieved_at=accepted.get("retrieved_at") if accepted.get("sha256") == sha else None,
            origin=origin,
            pin=pin,
            detail={k: v for k, v in info.items() if k in ("features", "layer", "file", "version", "counts", "data_as_of")},
        )
        say(log_tag, f"{key} {origin} (sha256 {'ok' if pin == 'match' else pin})")
    return ReferenceSet(files=files, warnings=warnings, requests=requests)
