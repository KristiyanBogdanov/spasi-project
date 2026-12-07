"""Build the two GeoJSON assets (districts, municipalities) from the official NSI GeoPackages.

Keys are the official EKATTE codes only - never a join by name. Simplification uses
``shapely.coverage_simplify`` in the source projection so shared borders stay shared.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from ..config import Settings
from ..methodology import load_methodology
from .reference import ReferenceSet, extracted_gpkg
from .runtime import EtlError, source_config

GEO_TRANSFORM_VERSION = "geo-1.0"
TOLERANCES_M = [50, 100, 150, 200, 300, 400, 600, 800, 1000, 1500, 2000]
ATTRIBUTION = "Източник: НСИ, Национален регистър на населените места"
LEGAL_NOTE = (
    "Административни единици по Регламент за изпълнение (ЕС) 2023/138 (набори с висока стойност). "
    "Проверката на конкретния лиценз е условие за публично публикуване на приложението."
)


@dataclass
class GeoAsset:
    level: str
    geojson: str
    feature_count: int
    meta: dict


def _to_geojson(codes: list[str], names: dict[str, str], geoms, decimals: int) -> str:
    import shapely

    features = []
    for code, geom in sorted(zip(codes, geoms), key=lambda t: t[0]):
        geometry = json.loads(shapely.to_geojson(geom))
        features.append({"type": "Feature", "properties": {"code": code, "name": names[code]}, "geometry": geometry})
    return json.dumps({"type": "FeatureCollection", "features": features}, ensure_ascii=False, separators=(",", ":"))


def _build_level(gdf, names: dict[str, str], max_bytes: int, decimals: int, bbox: dict) -> tuple[str, int, list[str]]:
    import geopandas as gpd
    import shapely

    codes = [str(c) for c in gdf["Identifier"]]
    if len(set(codes)) != len(codes):
        raise EtlError("geometry_duplicate_codes", "duplicate codes in the boundary layer")
    missing = sorted(set(codes) ^ set(names))
    if missing:
        raise EtlError("geometry_codes_mismatch", f"{len(missing)} codes differ between boundaries and EKATTE")
    source = gdf.geometry.values
    if not bool(shapely.is_valid(source).all()):
        raise EtlError("geometry_invalid_source", "invalid geometry in the source layer")
    grid = 10.0 ** (-decimals)
    chosen = None
    for tol in TOLERANCES_M:
        simplified = shapely.coverage_simplify(source, tol)
        if not bool(shapely.coverage_is_valid(simplified).all()):
            continue  # gaps or overlaps: try the next tolerance, never accept a broken coverage
        wgs = gpd.GeoSeries(simplified, crs=gdf.crs).to_crs(4326).values
        wgs = shapely.set_precision(wgs, grid, mode="pointwise")
        text = _to_geojson(codes, names, wgs, decimals)
        if len(text.encode("utf-8")) <= max_bytes:
            chosen = (tol, wgs, text)
            break
    if chosen is None:
        raise EtlError("geometry_size", "no simplification tolerance meets the size limit with a valid coverage")
    tol, wgs, text = chosen
    problems = []
    if bool(shapely.is_empty(wgs).any()):
        problems.append("empty_geometry")
    if not bool(shapely.is_valid(wgs).all()):
        wgs = shapely.make_valid(wgs)
        if not bool(shapely.is_valid(wgs).all()):
            problems.append("invalid_geometry")
        text = _to_geojson(codes, names, wgs, decimals)
    type_ids = set(int(t) for t in shapely.get_type_id(wgs))
    if not type_ids <= {3, 6}:
        problems.append("unexpected_geometry_type")
    minx, miny, maxx, maxy = shapely.total_bounds(wgs)
    if minx < bbox["min_lon"] or maxx > bbox["max_lon"] or miny < bbox["min_lat"] or maxy > bbox["max_lat"]:
        problems.append("coordinates_outside_expected_extent")
    if len(wgs) != len(codes):
        problems.append("feature_lost_in_simplification")
    return text, tol, problems


def build_geo_assets(
    settings: Settings,
    refs: ReferenceSet,
    districts: dict[str, str],
    municipalities: dict[str, tuple[str, str]],
    bbox_override: dict | None = None,
) -> tuple[list[GeoAsset], list[dict]]:
    """Return the two assets and the ``geo_sources`` manifest entries.

    ``districts``: code -> name; ``municipalities``: code -> (name, district_code) - both from EKATTE.
    """
    import geopandas as gpd

    cfg = source_config(settings)
    meth = load_methodology()["geometry"]
    bref = cfg["nsi"]["reference_pins"]["boundaries_reference"]
    bbox = bbox_override or meth["bbox"]
    assets: list[GeoAsset] = []
    sources: list[dict] = []
    plan = [
        ("district", "spatial_nuts_2024", bref["nuts"], districts, meth["max_districts_bytes"]),
        (
            "municipality",
            "spatial_lau_2024",
            bref["lau"],
            {c: v[0] for c, v in municipalities.items()},
            meth["max_municipalities_bytes"],
        ),
    ]
    for level, key, spec, names, max_bytes in plan:
        ref = refs.files[key]
        gpkg = extracted_gpkg(settings, ref)
        gdf = gpd.read_file(gpkg, layer=spec["layer"])
        if "unit_level" in spec:
            gdf = gdf[gdf["UnitLevel"] == spec["unit_level"]].reset_index(drop=True)
        source_crs = gdf.crs.to_string() if gdf.crs else ""
        if level == "municipality":
            wrong = [
                c for c, d in zip(gdf["Identifier"], gdf["DistrictCode"]) if c in municipalities and municipalities[c][1] != d
            ]
            orphan = [c for c, v in municipalities.items() if v[1] not in districts]
            if wrong or orphan:
                raise EtlError("geometry_hierarchy", f"{len(wrong) + len(orphan)} municipalities with a wrong parent")
        text, tol, problems = _build_level(gdf, names, max_bytes, meth["coordinate_decimals"], bbox)
        if problems:
            raise EtlError("geometry_check_failed", f"{level}: {','.join(problems)}")
        import hashlib

        sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
        meta = {
            "level": level,
            "url": ref.url,
            "file": spec["file"],
            "layer": spec["layer"],
            "reference_date": bref["as_of"],
            "boundaries_version": bref["version"],
            "retrieved_at": ref.retrieved_at,
            "archive_sha256": ref.sha256,
            "source_crs": source_crs,
            "target_crs": "EPSG:4326",
            "transform_version": GEO_TRANSFORM_VERSION,
            "simplification": "shapely.coverage_simplify",
            "tolerance_m": tol,
            "coordinate_decimals": meth["coordinate_decimals"],
            "feature_count": len(gdf),
            "geojson_sha256": sha,
            "attribution": ATTRIBUTION,
            "legal_note": LEGAL_NOTE,
        }
        assets.append(GeoAsset(level=level, geojson=text, feature_count=len(gdf), meta=meta))
        sources.append(meta)
    return assets, sources
