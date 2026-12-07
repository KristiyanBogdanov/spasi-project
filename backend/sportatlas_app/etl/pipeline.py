"""Offline pipeline: profile -> normalize -> history on the selected inputs.

The analysis scripts are run as subprocesses with their own environment, so the archive of the
analysis (``data-analysis/reports``, ``data-analysis/data/public``) is never overwritten.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

from ..config import Settings
from .inventory import InputSelection
from .runtime import EtlError, read_json, say, utc_now, write_json_atomic

STEPS = ["profile.py", "normalize.py", "history.py"]
OUTPUTS = ["snapshots.csv", "active_enriched.parquet", "deleted_enriched.parquet", "deletion_records.parquet"]


def rules_versions() -> dict:
    from sportatlas.identity import RULES_VERSION
    from sportatlas.reasons import REASON_RULES_VERSION

    return {"identity": RULES_VERSION, "mapping": "mapping-1.0", "reasons": REASON_RULES_VERSION}


def scripts_dir() -> Path:
    import sportatlas

    return Path(sportatlas.__file__).resolve().parent.parent / "scripts"


def run_pipeline(
    settings: Settings,
    selection: InputSelection,
    processed_dir: Path,
    reports_dir: Path,
    force: bool = False,
    log_tag: str = "pipeline",
) -> dict:
    """Run the three offline steps unless the same inputs were already processed successfully."""
    if not selection.pin:
        raise EtlError(
            "no_accepted_resources",
            "there is no accepted resource to process",
            "run the bootstrap without --offline so the registry can be downloaded",
        )
    if not any(p["snapshot_id"].startswith("A_") for p in selection.pin):
        raise EtlError("no_main_register_version", "no accepted version of the main register")
    if not any(p["snapshot_id"].startswith("D_") for p in selection.pin):
        raise EtlError(
            "no_deletion_list",
            "no accepted list of deleted clubs",
            "the history step needs at least one deletion list; re-run when the source is available",
        )
    state_path = processed_dir / "pipeline_state.json"
    wanted = {"input_manifest_hash": selection.input_manifest_hash, "rules": rules_versions()}
    state = read_json(state_path, {})
    if (
        not force
        and all(state.get(k) == v for k, v in wanted.items())
        and all((processed_dir / name).exists() for name in OUTPUTS)
    ):
        say(log_tag, "inputs unchanged since the last successful run; skipped")
        return {"skipped": True, **wanted}
    processed_dir.mkdir(parents=True, exist_ok=True)
    pin_path = processed_dir / "pipeline_pin.json"
    selection.write_pin(pin_path)
    env = dict(os.environ)
    env.update(
        {
            "SPORTATLAS_DATA_DIR": str(settings.data_dir),
            "SPORTATLAS_REPORTS_DIR": str(reports_dir),
            "SPORTATLAS_PROCESSED_DIR": str(processed_dir),
            "SPORTATLAS_PIN_MANIFEST": str(pin_path),
            "SPORTATLAS_SKIP_LOCAL_REFERENCE": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
    )
    timings = {}
    for step in STEPS:
        t0 = time.monotonic()
        proc = subprocess.run([sys.executable, str(scripts_dir() / step)], env=env, capture_output=True, text=True)
        timings[step] = round(time.monotonic() - t0, 1)
        if proc.returncode != 0:
            # stderr of the scripts may quote row values in a traceback: keep only the exception type
            last = (proc.stderr.strip().splitlines() or ["unknown error"])[-1].split(":")[0]
            raise EtlError(
                "pipeline_step_failed",
                f"{step} failed ({last})",
                "inspect the step by running it manually inside the etl container",
            )
        first_line = (proc.stdout.strip().splitlines() or [""])[0]
        say(log_tag, f"{step} ok in {timings[step]}s - {first_line}")
    write_json_atomic(state_path, {**wanted, "finished_at": utc_now(), "timings": timings})
    return {"skipped": False, **wanted, "timings": timings}
