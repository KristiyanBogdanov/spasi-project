"""``make privacy-check`` - run before every commit and at the end of every stage.

1. the existing check of the analysis reports and tables (``data-analysis/scripts/check_public.py``);
2. every file Git can see (tracked or about to be tracked) against the index of sensitive values and
   the e-mail / phone patterns; private paths must be invisible to Git;
3. ``bundle verify`` on the newest bundle;
4. a crawl of the running API (catalogue off) - responses and CSV exports are scanned;
5. no demographic fields in the OpenAPI document, the database schema or the UI texts.

Steps that need the raw cache (or a running API) are skipped with a clear message when it is missing;
pattern and column-name checks always run. Findings name the file and line, never the value.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
ANALYSIS = REPO / "data-analysis"
TEXT_SUFFIXES = {
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".json",
    ".md",
    ".yaml",
    ".yml",
    ".toml",
    ".css",
    ".html",
    ".sql",
    ".sh",
    ".cfg",
    ".ini",
    ".txt",
    ".csv",
    ".svg",
    ".mako",
    ".conf",
    ".example",
    "",
}
# Tests of the scanner itself must contain synthetic pattern literals; they are still checked against
# the index of real sensitive values.
PATTERN_ALLOWLIST = {
    "data-analysis/tests/test_privacy_population.py",
    "backend/tests/privacy/test_privacy_checks.py",
}
GENERATED = {"package-lock.json"}  # machine-written by npm: patterns only, no registry values possible
PRIVATE_SUFFIXES = {".parquet", ".gpkg", ".7z", ".geojson"}
DEMOGRAPHIC_WORDS = (
    "population",
    "per_capita",
    "per capita",
    "per_10k",
    "inhabitants",
    "census",
    "население",
    "на глава от",
    "жители",
    "10 000 души",
    "преброяване",
)
FORBIDDEN_KEYS = {
    "club_name",
    "eik",
    "registration_no",
    "regno",
    "address",
    "phone",
    "email",
    "representation",
    "reg_key",
    "entity_key",
    "legal_entity_id",
    "deletion_reason",
    "seat",
    "display_name",
    "name_rev",
    "certificate_no",
}
CLEAN_ENV_PREFIX = "SPORTATLAS_"


def out(msg: str) -> None:
    print(f"[privacy-check] {msg}", flush=True)


def _clean_env() -> dict:
    return {k: v for k, v in os.environ.items() if not k.startswith(CLEAN_ENV_PREFIX)}


def step_check_public() -> bool:
    """Run the analysis check; its timestamp-only outputs are restored so the archive stays unchanged."""
    volatile = [
        ANALYSIS / "reports" / "tables" / "public_export_check.csv",
        ANALYSIS / "reports" / "tables" / "public_export_findings.csv",
        ANALYSIS / "data" / "public" / "public_manifest.csv",
    ]
    before = {p: p.read_bytes() for p in volatile if p.exists()}
    proc = subprocess.run(
        [sys.executable, str(ANALYSIS / "scripts" / "check_public.py")],
        env=_clean_env(),
        capture_output=True,
        text=True,
        cwd=ANALYSIS,
    )
    line = (proc.stdout.strip().splitlines() or ["no output"])[0]
    out(f"1/5 analysis artefacts: {line}")
    if proc.returncode == 0:
        strip = lambda b: re.sub(rb"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", b"", b)  # noqa: E731
        for p, old in before.items():
            if p.exists() and strip(p.read_bytes()) == strip(old):
                p.write_bytes(old)
    else:
        for extra in proc.stdout.strip().splitlines()[1:8]:
            out(f"    {extra}")
    return proc.returncode == 0


def git_visible_files() -> list[Path]:
    res = subprocess.run(
        ["git", "-C", str(REPO), "ls-files", "--cached", "--others", "--exclude-standard"],
        capture_output=True,
        text=True,
        check=True,
    )
    return [REPO / line for line in res.stdout.splitlines() if line]


def _pattern_hits(text: str) -> list[tuple[str, int]]:
    from sportatlas.privacy import EMAIL_ALLOWLIST, EMAIL_RE, PHONE_RE

    hits = []
    for m in EMAIL_RE.finditer(text):
        if m.group(0).lower() not in EMAIL_ALLOWLIST and not m.group(0).lower().endswith((".png", ".svg", ".jpg")):
            hits.append(("email_pattern", m.start()))
    for m in PHONE_RE.finditer(text):
        before = text[m.start() - 1] if m.start() else " "
        after = text[m.end()] if m.end() < len(text) else " "
        if before.isalnum() or after.isalnum() or before in "+/=_" or after in "+/=_":
            continue  # part of a hash, an integrity string or an identifier - not a phone number
        hits.append(("phone_pattern", m.start()))
    return hits


def load_index():
    from sportatlas.common import EGOV_RAW

    from .bundle_verify import build_sensitive_index

    return build_sensitive_index(Path(EGOV_RAW))


def step_git_files(index) -> bool:
    from sportatlas.privacy import scan_text

    files = git_visible_files()
    problems: list[str] = []
    private = []
    for f in files:
        rel = f.relative_to(REPO)
        parts = rel.parts
        if (
            ("raw" in parts and "data" in parts)
            or "private" in parts
            or ("data" in parts and "work" in parts)
            or f.suffix.lower() in PRIVATE_SUFFIXES
            or rel.name == ".env"
        ):
            private.append(str(rel))
    scanned = 0
    for f in files:
        rel = f.relative_to(REPO)
        if rel.parts[:2] == ("data-analysis", "reports") or rel.parts[:2] == ("frontend", "dist"):
            continue
        if f.suffix.lower() not in TEXT_SUFFIXES or not f.is_file() or f.stat().st_size > 5_000_000:
            continue
        try:
            text = f.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        scanned += 1
        hits = [] if str(rel) in PATTERN_ALLOWLIST else _pattern_hits(text)
        if index and rel.name not in GENERATED:
            hits += [(h["kind"], h["position"]) for h in scan_text(text, index) if h["kind"].startswith("registry_")]
        for kind, pos in hits:
            problems.append(f"{rel}:{text.count(chr(10), 0, pos) + 1} {kind}")
    # the built frontend (what a browser actually receives) is scanned as well when it exists
    dist = REPO / "frontend" / "dist"
    built = 0
    if dist.exists():
        for f in sorted(
            x for x in dist.rglob("*") if x.is_file() and x.suffix.lower() in (".js", ".css", ".html", ".json", ".svg")
        ):
            text = f.read_text(encoding="utf-8", errors="replace")
            built += 1
            hits = [(k, pos) for k, pos in _pattern_hits(text) if k == "email_pattern"]
            if index:
                hits += [
                    (h["kind"], h["position"])
                    for h in scan_text(text, index)
                    if h["kind"].startswith("registry_") and h["kind"] != "registry_eik_value"
                ]
            for kind, _pos in hits:
                problems.append(f"{f.relative_to(REPO)} {kind}")
    out(
        f"2/5 git-visible files: scanned {scanned} (+{built} built frontend files), findings {len(problems)}, "
        f"private paths visible {len(private)}"
        + ("" if index else " (sensitive-value index unavailable: raw cache missing - patterns only)")
    )
    for p in problems[:20]:
        out(f"    FINDING {p}")
    for p in private[:20]:
        out(f"    PRIVATE PATH VISIBLE TO GIT {p}")
    return not problems and not private


def step_bundle(index) -> bool:
    from sportatlas.common import DATA_DIR, NSI_RAW

    from .bundle_verify import official_reference_names, verify_bundle

    root = Path(DATA_DIR) / "work" / "bundles"
    bundles = (
        sorted((p for p in root.glob("r-*") if (p / "manifest.json").exists()), key=lambda p: p.stat().st_mtime)
        if root.exists()
        else []
    )
    if not bundles:
        out("3/5 bundle verify: SKIPPED (no bundle in the data directory yet)")
        return True
    bundle = bundles[-1]
    checks = verify_bundle(bundle, index, official_names=official_reference_names(Path(NSI_RAW)))
    failed = [c for c in checks if c.critical and not c.passed]
    out(f"3/5 bundle verify ({bundle.name}): {len(checks)} checks, {len(failed)} failed")
    for c in failed:
        out(f"    FAILED {c.check_id}: {c.detail}")
    return not failed


def _walk_keys(obj, found: set[str]) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            found.add(str(k))
            _walk_keys(v, found)
    elif isinstance(obj, list):
        for v in obj:
            _walk_keys(v, found)


def crawl_targets(base: str) -> list[str]:
    """Representative requests for every public route (built from the API's own answers)."""

    def get(path: str):
        with urllib.request.urlopen(base + path, timeout=30) as resp:  # noqa: S310 - fixed local base URL
            return json.loads(resp.read().decode("utf-8"))

    dims = get("/api/v1/dimensions")
    snaps = [s["label"] for s in get("/api/v1/snapshots")["data"]["active"]]
    a, b = snaps[0], snaps[-1]
    d0 = dims["data"]["districts"][0]["code"]
    m0 = dims["data"]["municipalities"][0]["code"]
    sports = [s["id"] for s in dims["data"]["sports"]][:3]
    feds = [f["id"] for f in dims["data"]["federations"]][:3]
    q = []
    q += [
        "/healthz",
        "/readyz",
        "/capabilities",
        "/status",
        "/metadata",
        "/snapshots",
        "/dimensions",
        "/overview",
        f"/overview?snapshot={a}",
    ]
    for level in ("district", "municipality"):
        q += [
            f"/regions?level={level}",
            f"/regions?level={level}&metric=entities&sport={sports[0]}",
            f"/regions?level={level}&metric=diversity&b={b}&snapshot={a}",
        ]
    q += [
        f"/regions?level=municipality&district={d0}",
        f"/regions/district/{d0}",
        f"/regions/municipality/{m0}",
        "/history?metric=registrations",
        f"/history?metric=entities&dim=region&level=district&series={d0}",
        f"/history?metric=registrations&dim=sport&series={','.join(sports)}&granularity=year",
        f"/transitions?a={a}&b={b}",
        f"/transitions?a={a}&b={b}&level=district&region={d0}",
        f"/transitions/consecutive?from={a}&to={b}",
        "/events?type=registrations&granularity=year",
        "/events?type=deletions&granularity=month",
        f"/compare?kind=district&ids={d0},{dims['data']['districts'][1]['code']}",
        f"/compare?kind=sport&ids={','.join(sports[:2])}&a={a}&b={b}",
        "/sports",
        f"/sports/{sports[0]}",
        "/federations",
        f"/federations/{feds[0]}",
        "/geometry/district",
        "/geometry/municipality",
        "/clubs?q=test",
    ]
    for report, params in (
        ("overview_sports", ""),
        ("overview_districts", ""),
        ("overview_history", ""),
        ("regions", "?level=municipality"),
        ("region_profile", f"?level=district&code={d0}"),
        ("history", "?metric=registrations"),
        ("transitions", f"?a={a}&b={b}"),
        ("transitions_consecutive", ""),
        ("events", "?type=deletions"),
        ("compare", f"?kind=district&ids={d0},{dims['data']['districts'][1]['code']}"),
        ("sports", ""),
        ("federations", ""),
        ("sport_profile", f"?id={sports[0]}"),
        ("federation_profile", f"?id={feds[0]}"),
        ("snapshots", ""),
    ):
        q.append(f"/export/{report}.csv{params}")
    return ["/api/v1" + p for p in q]


def step_api(index) -> bool:
    from sportatlas.privacy import scan_text

    base = os.environ.get("SPORTATLAS_API_BASE", "http://127.0.0.1:" + os.environ.get("WEB_PORT", "8080"))
    try:
        with urllib.request.urlopen(base + "/api/v1/capabilities", timeout=5) as resp:  # noqa: S310
            caps = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError):
        out(f"4/5 API crawl: SKIPPED (no API at {base}; start the stack with `make up`)")
        return True
    if not caps.get("current_revision"):
        out("4/5 API crawl: SKIPPED (the API has no published data yet)")
        return True
    note = ""
    if caps.get("catalog"):
        note = " (catalogue is ON locally: /clubs is excluded; the crawl covers the aggregate routes)"
    problems: list[str] = []
    n = 0
    for path in crawl_targets(base):
        if caps.get("catalog") and path.startswith("/api/v1/clubs"):
            continue
        try:
            with urllib.request.urlopen(base + path, timeout=60) as resp:  # noqa: S310
                body = resp.read().decode("utf-8", errors="replace")
                ctype = resp.headers.get("Content-Type", "")
        except urllib.error.HTTPError as exc:
            body, ctype = exc.read().decode("utf-8", errors="replace"), exc.headers.get("Content-Type", "")
            if exc.code >= 500:
                problems.append(f"{path} http_{exc.code}")
        n += 1
        scan_body = body
        if "/geometry/" in path:  # coordinates only: scan the feature properties
            gj = json.loads(body)
            scan_body = "\n".join(json.dumps(f["properties"], ensure_ascii=False) for f in gj.get("features", []))
        kinds = {k for k, _ in _pattern_hits(scan_body)}
        if index:
            kinds |= {h["kind"] for h in scan_text(scan_body, index) if h["kind"].startswith("registry_")}
        if "json" in ctype and "/geometry/" not in path:
            keys: set[str] = set()
            _walk_keys(json.loads(body), keys)
            kinds |= {f"forbidden_key:{k}" for k in keys & FORBIDDEN_KEYS}
            kinds |= {"demographic_key" for k in keys if any(w in k.lower() for w in DEMOGRAPHIC_WORDS)}
        for kind in sorted(kinds):
            problems.append(f"{path.split('?')[0]} {kind}")
    out(f"4/5 API crawl: {n} requests, findings {len(problems)}{note}")
    for p in problems[:20]:
        out(f"    FINDING {p}")
    return not problems


def step_demographic() -> bool:
    targets = [REPO / "backend" / "openapi.json", REPO / "frontend" / "src" / "i18n" / "bg.ts"]
    targets += sorted((REPO / "backend" / "alembic" / "versions").glob("*.py"))
    targets += sorted((REPO / "backend" / "sportatlas_app" / "api").rglob("*.py"))
    targets += sorted((REPO / "backend" / "sportatlas_app" / "domain").rglob("*.py"))
    hits = []
    checked = 0
    allow = (
        "не се използват",
        "няма демографски",
        "no demographic",
        "not supported",
        "demographic_words",
        "демографски данни не",
    )
    for path in targets:
        if not path.exists():
            continue
        checked += 1
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            low = line.lower()
            if any(w in low for w in DEMOGRAPHIC_WORDS) and not any(a in low for a in allow):
                hits.append(f"{path.relative_to(REPO)}:{n}")
    out(f"5/5 demographic fields: {checked} files checked, findings {len(hits)}")
    for h in hits[:20]:
        out(f"    FINDING {h}")
    return not hits


def main() -> int:
    ok = step_check_public()
    try:
        index = load_index()
    except Exception as exc:  # noqa: BLE001
        out(f"sensitive-value index could not be built ({type(exc).__name__}); continuing with patterns only")
        index = None
    ok = step_git_files(index) and ok
    ok = step_bundle(index) and ok
    ok = step_api(index) and ok
    ok = step_demographic() and ok
    out("RESULT: " + ("no findings" if ok else "FINDINGS - do not commit"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
