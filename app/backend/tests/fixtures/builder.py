"""Build a complete fixture data directory through the real pipeline, from synthetic data only."""
from __future__ import annotations

import shutil
from pathlib import Path

from sportatlas_app.config import Settings

from . import synthetic


def write_reference(settings: Settings) -> None:
    """Synthetic EKATTE archives, a placeholder LAU archive and the derived GeoJSON."""
    from sportatlas_app.etl.reference import build_geometry

    ref = settings.reference_dir
    ref.mkdir(parents=True, exist_ok=True)
    for year in (2022, 2023, 2024, 2025):
        (ref / f"ekatte_archive_{year}.zip").write_bytes(synthetic.ekatte_zip_bytes(rename_first=year == 2022))
    (ref / "spatial_lau_2024.7z").write_bytes(b"7z\xbc\xaf\x27\x1c synthetic placeholder")
    names = {c: n for c, n, _ in synthetic.municipalities()}
    dnames = dict(zip(synthetic.district_codes(), synthetic.DISTRICT_NAMES))
    build_geometry(synthetic.municipality_polygons(), names, dnames, settings.geo_dir)


def build_fixture_data_dir(target: Path, mains=None, deletions=None) -> Path:
    from sportatlas_app.etl import orchestrate

    target = Path(target)
    if target.exists():
        shutil.rmtree(target)
    settings = Settings(data_dir=target, sync_enabled=False)
    settings.ensure_dirs()
    write_reference(settings)
    if mains is None:
        mains, deletions, _ = synthetic.generate()
    transport = synthetic.MockTransport(mains + (deletions or []))
    ok = orchestrate.bootstrap(settings, transport=transport, verify_pins=False)
    if not ok:
        raise RuntimeError("fixture bootstrap failed")
    return target
