"""High-level steps shared by the CLI, the bootstrap and the sync runner."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import Engine

from ..config import Settings
from .bundle_build import BundleInfo, build_bundle
from .bundle_verify import Check, build_sensitive_index, official_reference_names, verify_bundle
from .inventory import InputSelection, load_reviewed, reconcile_reviewed, select_inputs
from .pipeline import run_pipeline
from .publish import current_revision
from .reference import ReferenceSet
from .runtime import EtlError, say


def prepare_inputs(settings: Settings, pin_override: dict[str, str | None] | None = None) -> InputSelection:
    reviewed = load_reviewed()
    if pin_override is None:
        reconcile_reviewed(settings, reviewed)
    return select_inputs(settings, reviewed, pin_override)


def run_pipeline_default(settings: Settings, selection: InputSelection, force: bool = False, log_tag: str = "pipeline") -> dict:
    return run_pipeline(settings, selection, settings.processed, settings.work / "reports", force=force, log_tag=log_tag)


def build_default(
    settings: Settings, refs: ReferenceSet, selection: InputSelection, out_root: Path | None = None, log_tag: str = "bundle"
) -> BundleInfo:
    return build_bundle(
        settings,
        refs,
        selection,
        settings.processed,
        settings.work / "reports",
        out_root or settings.bundles,
        settings.bootstrap_source,
        catalog_out=settings.processed / "catalog_names.parquet",
        log_tag=log_tag,
    )


def verify_default(settings: Settings, bundle: BundleInfo, engine: Engine | None, log_tag: str = "bundle") -> list[Check]:
    """Verify a bundle; a verified bundle is marked so an interrupted run does not verify it twice."""
    marker = bundle.path / ".verified"
    if marker.exists():
        say(log_tag, f"bundle {bundle.revision_id} was already verified")
        return []
    current_label = None
    if engine is not None:
        with engine.connect() as conn:
            cur = current_revision(conn)
            current_label = cur["latest_active_label"] if cur and cur["data_mode"] == bundle.manifest["data_mode"] else None
    index = build_sensitive_index(settings.egov_raw)
    expected = None
    if bundle.manifest["data_mode"] == "fixture":
        expected = {
            "districts": bundle.manifest["counts"]["districts"],
            "municipalities": bundle.manifest["counts"]["municipalities"],
        }
    checks = verify_bundle(
        bundle.path,
        index,
        expected_counts=expected,
        current_latest_label=current_label,
        official_names=official_reference_names(settings.nsi_raw),
    )
    failed = [c for c in checks if c.critical and not c.passed]
    privacy = next((c for c in checks if c.check_id == "privacy_scan"), None)
    say(
        log_tag,
        f"verify: {len(checks)} checks, {len(failed)} failed; privacy scan "
        f"{'0 findings' if privacy and privacy.passed else 'FINDINGS'}",
    )
    if failed:
        for c in failed:
            say(log_tag, f"FAILED {c.check_id}: {c.detail}")
        raise EtlError(
            "bundle_verification_failed",
            f"{len(failed)} critical checks failed: " + ", ".join(c.check_id for c in failed),
            "nothing was published; the current revision (if any) is unchanged",
        )
    marker.write_text("ok\n", encoding="utf-8")
    return checks
