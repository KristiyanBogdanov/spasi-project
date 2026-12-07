#!/usr/bin/env python3
"""Latency of the main API routes with concurrent readers (NF-03): p50 / p95, cold and warm.

  python backend/scripts/bench.py [--base http://127.0.0.1:8080] [--readers 10] [--rounds 3]

"Cold" requests carry parameter combinations the server has not seen (its response cache cannot
help); "warm" repeats exactly the same requests. Only aggregate routes are called.
"""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor


def get(url: str) -> tuple[float, int]:
    t0 = time.perf_counter()
    with urllib.request.urlopen(url, timeout=60) as resp:  # noqa: S310 - local base URL given by the operator
        resp.read()
        status = resp.status
    return (time.perf_counter() - t0) * 1000, status


def get_json(url: str):
    with urllib.request.urlopen(url, timeout=60) as resp:  # noqa: S310
        return json.loads(resp.read().decode("utf-8"))


def build_requests(base: str, salt: int) -> dict[str, list[str]]:
    api = base + "/api/v1"
    snaps = [s["label"] for s in get_json(api + "/snapshots")["data"]["active"]]
    dims = get_json(api + "/dimensions")["data"]
    sports = [s["id"] for s in dims["sports"] if s["present"]]
    districts = [d["code"] for d in dims["districts"]]
    municipalities = [m["code"] for m in dims["municipalities"]]
    pick = lambda seq, i: seq[(i + salt) % len(seq)]  # noqa: E731
    out: dict[str, list[str]] = {"overview": [], "regions": [], "history": [], "compare": []}
    for i in range(12):
        snap = pick(snaps, i * 3)
        out["overview"].append(f"{api}/overview?snapshot={snap}")
        out["regions"].append(
            f"{api}/regions?level={'municipality' if i % 2 else 'district'}&snapshot={snap}"
            f"&metric={('registrations', 'entities', 'diversity')[i % 3]}&sport={pick(sports, i)},{pick(sports, i + 7)}"
        )
        out["regions"].append(
            f"{api}/regions?level=municipality&snapshot={snaps[0]}&b={snap}"
            if snap != snaps[0]
            else f"{api}/regions?level=municipality&snapshot={snap}"
        )
        out["history"].append(
            f"{api}/history?metric={('registrations', 'entities', 'diversity', 'reach_municipalities')[i % 4]}"
            f"&dim=region&level=district&series={pick(districts, i)},{pick(districts, i + 5)},{pick(districts, i + 9)}"
        )
        out["history"].append(
            f"{api}/history?metric=registrations&dim=sport&series={pick(sports, i)},{pick(sports, i + 3)}"
            f"&level=municipality&region={pick(municipalities, i * 7)}"
        )
        out["compare"].append(
            f"{api}/compare?kind=municipality&ids={pick(municipalities, i)},{pick(municipalities, i + 11)},"
            f"{pick(municipalities, i + 23)}&a={snaps[len(snaps) // 2]}&b={snaps[-1]}&context=true&sport={pick(sports, i)}"
        )
    return out


def run(urls: list[tuple[str, str]], readers: int) -> dict[str, list[float]]:
    times: dict[str, list[float]] = {}
    with ThreadPoolExecutor(max_workers=readers) as pool:
        for (group, _url), (ms, status) in zip(urls, pool.map(lambda u: get(u[1]), urls)):
            if status != 200:
                raise SystemExit(f"unexpected status {status}")
            times.setdefault(group, []).append(ms)
    return times


def pct(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(q * (len(ordered) - 1))))]


def report(title: str, times: dict[str, list[float]]) -> float:
    print(f"\n{title}")
    print(f"{'route':<10}{'n':>5}{'p50 ms':>10}{'p95 ms':>10}{'max ms':>10}")
    everything: list[float] = []
    for group, values in times.items():
        everything += values
        print(f"{group:<10}{len(values):>5}{statistics.median(values):>10.1f}{pct(values, 0.95):>10.1f}{max(values):>10.1f}")
    print(
        f"{'all':<10}{len(everything):>5}{statistics.median(everything):>10.1f}{pct(everything, 0.95):>10.1f}{max(everything):>10.1f}"
    )
    return pct(everything, 0.95)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="http://127.0.0.1:8080")
    ap.add_argument("--readers", type=int, default=10)
    ap.add_argument("--rounds", type=int, default=3)
    args = ap.parse_args()
    caps = get_json(args.base + "/api/v1/capabilities")
    print(f"machine: {platform.machine()} {platform.system()} {platform.release()}, python {platform.python_version()}")
    print(f"target: {args.base}  revision {caps['current_revision']}  data mode {caps['data_mode']}  readers {args.readers}")
    salt = int(time.time()) % 997  # a different parameter mix on every run, so the cold pass is really cold
    requests = build_requests(args.base, salt)
    urls = [(g, u) for g, group in requests.items() for u in group]
    cold = run(urls, args.readers)
    p95_cold = report(f"COLD (first time each of {len(urls)} distinct requests is seen)", cold)
    warm: dict[str, list[float]] = {}
    for _ in range(args.rounds):
        for g, values in run(urls, args.readers).items():
            warm.setdefault(g, []).extend(values)
    p95_warm = report(f"WARM ({args.rounds} repetitions of the same requests)", warm)
    target = 1000.0
    print(
        f"\ntarget p95 <= {target:.0f} ms: cold {'PASS' if p95_cold <= target else 'FAIL'} ({p95_cold:.1f} ms), "
        f"warm {'PASS' if p95_warm <= target else 'FAIL'} ({p95_warm:.1f} ms)"
    )
    return 0 if p95_warm <= target else 1


if __name__ == "__main__":
    raise SystemExit(main())
