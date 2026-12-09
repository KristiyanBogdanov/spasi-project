"""NSI reference data: EKATTE archives and LAU boundaries (spec §3.2).

Files are kept in <data>/reference/ (needed to rebuild geography). The geometry is built once into
<data>/geo/{municipalities,districts}.geojson.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from sportatlas.common import sha256_file
from sportatlas.geo import Ekatte, load_ekatte
from sportatlas.reference import codes_sha256, inspect_ekatte_zip, is_7z

from .. import logs
from ..config import Settings, sources_config

log = logs.get("reference")

BG_BOUNDS = (22.3, 41.2, 28.7, 44.3)  # lon_min, lat_min, lon_max, lat_max
EXPECTED_DISTRICTS = 28
EXPECTED_MUNICIPALITIES = 265


class ReferenceError(Exception):
    """Reference data is missing or does not match the pinned content."""


@dataclass
class Reference:
    ekatte: Ekatte
    ekatte_as_of: str  # display, e.g. "31.12.2025"
    boundaries_version: str  # "2024.1"
    boundaries_as_of: str  # "31.12.2024"


def _display(iso: str) -> str:
    y, m, d = iso.split("-")
    return f"{d}.{m}.{y}"


def reference_files(cfg: dict) -> dict[str, tuple[str, str]]:
    """key -> (file name in reference/, download URL)."""
    nsi = cfg["nsi"]
    out = {f"ekatte_archive_{y}": (f"ekatte_archive_{y}.zip", nsi["ekatte_archive_json_template"].format(year=y))
           for y in nsi["ekatte_archive_years"]}
    out["spatial_lau_2024"] = ("spatial_lau_2024.7z", nsi["spatial_downloads"]["lau_2024"])
    return out


def ensure_reference_files(settings: Settings, session=None, offline: bool = False, verify_pins: bool = True) -> None:
    """Download missing reference files (sequentially, through the polite session) and verify them."""
    cfg = sources_config()
    ref_dir = settings.reference_dir
    ref_dir.mkdir(parents=True, exist_ok=True)
    for key, (name, url) in reference_files(cfg).items():
        path = ref_dir / name
        if not path.exists():
            if offline or session is None:
                raise ReferenceError(f"missing reference file {name} (offline)")
            resp = session.request("GET", url)
            if resp.status_code != 200:
                raise ReferenceError(f"{key}: HTTP {resp.status_code}")
            body = resp.content
            if key.startswith("ekatte"):
                check = inspect_ekatte_zip(body)
                if not check["valid"]:
                    raise ReferenceError(f"{key}: invalid archive ({';'.join(check['problems'])})")
            elif not is_7z(body):
                raise ReferenceError(f"{key}: not a 7z archive")
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_bytes(body)
            tmp.replace(path)
            log.info("[reference] downloaded %s (%d bytes)", key, len(body))
        if verify_pins:
            verify_pin(key, path, cfg)


def verify_pin(key: str, path: Path, cfg: dict) -> str:
    """Equal hash -> ok; different hash but same official codes -> warning; different content -> stop."""
    pins = cfg["nsi"]["reference_pins"]
    pin = pins["files"].get(key)
    digest = sha256_file(path)
    if pin is None or pin["sha256"] == digest:
        return "ok"
    if key.startswith("ekatte"):
        info = inspect_ekatte_zip(path.read_bytes())
        hashes = info.get("code_hashes", {})
        same = (hashes.get("ek_obl.json") == pins["district_codes_sha256"]
                and hashes.get("ek_obst.json") == pins["municipality_codes_sha256"])
    else:
        codes = lau_codes(path)
        same = (codes_sha256(codes) == pins["municipality_codes_sha256"]
                and codes_sha256({c[:3] for c in codes}) == pins["district_codes_sha256"])
    if same:
        log.warning("[reference] %s: hash differs from the pin, codes are equal; accepted", key)
        return "warning"
    raise ReferenceError(f"{key}: content differs from the pinned reference; review needed")


def _extract_gpkg(archive: Path, target_dir: Path) -> Path:
    import py7zr

    target_dir.mkdir(parents=True, exist_ok=True)
    existing = sorted(target_dir.glob("*.gpkg"))
    if existing:
        return existing[0]
    with py7zr.SevenZipFile(archive) as z:
        z.extractall(target_dir)
    found = sorted(target_dir.rglob("*.gpkg"))
    if not found:
        raise ReferenceError("LAU archive holds no GeoPackage")
    return found[0]


def read_lau(path: Path):
    """Municipality polygons in the source CRS (EPSG:9391), columns: code, geometry."""
    import geopandas as gpd

    cfg = sources_config()["nsi"]["reference_pins"]["boundaries_reference"]["lau"]
    gpkg = _extract_gpkg(path, path.parent / "extracted_lau") if path.suffix == ".7z" else path
    gdf = gpd.read_file(gpkg, layer=cfg["layer"])
    return gdf[["Identifier", "geometry"]].rename(columns={"Identifier": "code"})


def lau_codes(path: Path) -> set[str]:
    return set(read_lau(path)["code"])


def load_reference(settings: Settings) -> Reference:
    cfg = sources_config()
    years = sorted(cfg["nsi"]["ekatte_archive_years"])
    ref_dir = settings.reference_dir
    latest = ref_dir / f"ekatte_archive_{years[-1]}.zip"
    older = [ref_dir / f"ekatte_archive_{y}.zip" for y in years[:-1] if (ref_dir / f"ekatte_archive_{y}.zip").exists()]
    if not latest.exists():
        raise ReferenceError("EKATTE archive missing")
    ek = load_ekatte(latest, older)
    pins = cfg["nsi"]["reference_pins"]
    return Reference(ek, _display(pins["ekatte_reference"]["as_of"]), pins["boundaries_reference"]["version"],
                     _display(pins["boundaries_reference"]["as_of"]))


# ---------- geometry ----------

def build_geometry(muni_gdf, muni_names: dict[str, str], district_names: dict[str, str], out_dir: Path,
                   tolerance_m: float = 120.0, expected=(EXPECTED_MUNICIPALITIES, EXPECTED_DISTRICTS)) -> dict:
    """Simplify municipalities as a coverage (shared borders stay shared), dissolve districts, check, write.

    ``muni_gdf``: GeoDataFrame with columns code, geometry in a projected CRS (EPSG:9391 for NSI data).
    """
    import shapely

    gdf = muni_gdf[["code", "geometry"]].copy().sort_values("code").reset_index(drop=True)
    gdf["geometry"] = shapely.coverage_simplify(gdf.geometry.values, tolerance_m, simplify_boundary=True)
    gdf["geometry"] = gdf.geometry.make_valid()
    gdf["district"] = gdf["code"].str[:3]
    wgs = gdf.to_crs(4326)
    districts = wgs.dissolve(by="district", as_index=False)[["district", "geometry"]].rename(columns={"district": "code"})
    problems = []
    n_m, n_d = expected
    if wgs["code"].nunique() != n_m or len(wgs) != n_m:
        problems.append(f"municipalities:{wgs['code'].nunique()}")
    if districts["code"].nunique() != n_d:
        problems.append(f"districts:{districts['code'].nunique()}")
    if not set(wgs["district"]) <= set(districts["code"]):
        problems.append("municipality_without_district")
    for name, frame in (("municipalities", wgs), ("districts", districts)):
        if not frame.geometry.is_valid.all() or frame.geometry.is_empty.any():
            problems.append(f"{name}_invalid_geometry")
        b = frame.total_bounds
        if b[0] < BG_BOUNDS[0] or b[1] < BG_BOUNDS[1] or b[2] > BG_BOUNDS[2] or b[3] > BG_BOUNDS[3]:
            problems.append(f"{name}_outside_bulgaria")
    missing_names = [c for c in wgs["code"] if c not in muni_names] + [c for c in districts["code"] if c not in district_names]
    if missing_names:
        problems.append(f"codes_without_ekatte_name:{len(missing_names)}")
    if problems:
        raise ReferenceError("geometry checks failed: " + ", ".join(problems))
    out_dir.mkdir(parents=True, exist_ok=True)
    sizes = {}
    for name, frame, props in (
        ("municipalities", wgs, lambda r: {"code": r.code, "name": muni_names[r.code], "district": r.district}),
        ("districts", districts, lambda r: {"code": r.code, "name": district_names[r.code]}),
    ):
        features = [{"type": "Feature", "properties": props(r), "geometry": _round_geom(r.geometry)}
                    for r in frame.itertuples(index=False)]
        data = json.dumps({"type": "FeatureCollection", "features": features}, ensure_ascii=False,
                          separators=(",", ":")).encode("utf-8")
        tmp = out_dir / f"{name}.geojson.tmp"
        tmp.write_bytes(data)
        tmp.replace(out_dir / f"{name}.geojson")
        sizes[name] = len(data)
    log.info("[reference] geometry written: municipalities %d bytes, districts %d bytes", sizes["municipalities"],
             sizes["districts"])
    return sizes


def _round_geom(geom) -> dict:
    import shapely

    gj = json.loads(shapely.to_geojson(geom))

    def rnd(c):
        if isinstance(c, (list, tuple)) and c and isinstance(c[0], (int, float)):
            return [round(c[0], 5), round(c[1], 5)]
        return [rnd(x) for x in c]

    gj["coordinates"] = rnd(gj["coordinates"])
    return gj


def ensure_geometry(settings: Settings, ref: Reference) -> None:
    geo = settings.geo_dir
    if (geo / "municipalities.geojson").exists() and (geo / "districts.geojson").exists():
        return
    lau = read_lau(settings.reference_dir / "spatial_lau_2024.7z")
    muni_names = dict(zip(ref.ekatte.municipalities["municipality_code"], ref.ekatte.municipalities["name"]))
    dist_names = dict(zip(ref.ekatte.districts["district_code"], ref.ekatte.districts["name"]))
    build_geometry(lau, muni_names, dist_names, geo)

