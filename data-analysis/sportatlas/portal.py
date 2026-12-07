"""HTTP transport for the production open data portal (data.egov.bg) using its public API."""
from __future__ import annotations

import json
import time
from pathlib import Path

import requests

from .common import atomic_write_json, utc_now_iso
from .sync import DownloadResult, TransportError


class PoliteSession:
    """requests wrapper with timeouts, bounded retries with backoff and a minimum request interval."""

    def __init__(self, http_cfg: dict):
        self.cfg = http_cfg
        self.session = requests.Session()
        self.session.headers["User-Agent"] = http_cfg["user_agent"]
        self._last = 0.0
        self.request_log: list[dict] = []

    def _retry_delay(self, resp: requests.Response, attempt: int) -> float:
        """Backoff for a retryable status; a numeric Retry-After header is honoured (capped)."""
        backoff = self.cfg["backoff_base_s"] * (2**attempt)
        retry_after = resp.headers.get("Retry-After", "")
        if retry_after.strip().isdigit():
            return min(max(float(retry_after), backoff), float(self.cfg.get("max_retry_after_s", 120)))
        return backoff

    def request(self, method: str, url: str, **kwargs) -> requests.Response:
        timeout = (self.cfg["connect_timeout_s"], self.cfg["read_timeout_s"])
        last_exc: Exception | None = None
        for attempt in range(self.cfg["max_retries"] + 1):
            wait = self.cfg["min_interval_s"] - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            entry = {"at": utc_now_iso(), "method": method, "url": url, "attempt": attempt + 1}
            try:
                resp = self.session.request(method, url, timeout=timeout, **kwargs)
                entry["status"] = resp.status_code
                self.request_log.append(entry)
                if resp.status_code in (429, 500, 502, 503, 504) and attempt < self.cfg["max_retries"]:
                    time.sleep(self._retry_delay(resp, attempt))
                    continue
                return resp
            except (requests.ConnectionError, requests.Timeout) as exc:
                entry["error"] = type(exc).__name__
                self.request_log.append(entry)
                last_exc = exc
                if attempt < self.cfg["max_retries"]:
                    time.sleep(self.cfg["backoff_base_s"] * (2**attempt))
        raise TransportError(f"{method} {url}: {type(last_exc).__name__}")


class EgovTransport:
    """Implements the sync.Transport protocol against the production API."""

    def __init__(self, cfg: dict, api_cache_dir: Path | None = None):
        self.egov = cfg["egov"]
        self.http = PoliteSession(cfg["http"])
        self.api_cache_dir = api_cache_dir

    def _post(self, operation: str, payload: dict) -> dict:
        url = f"{self.egov['api_base']}/{operation}"
        resp = self.http.request("POST", url, json=payload)
        if resp.status_code != 200:
            raise TransportError(f"{operation}: HTTP {resp.status_code}")
        try:
            data = resp.json()
        except json.JSONDecodeError as exc:
            raise TransportError(f"{operation}: invalid JSON") from exc
        if not data.get("success"):
            raise TransportError(f"{operation}: success=false")
        return data

    def _cache(self, name: str, obj) -> None:
        if self.api_cache_dir is not None:
            atomic_write_json(self.api_cache_dir / name, obj)

    def dataset_details(self) -> dict:
        data = self._post("getDatasetDetails", {"dataset_uri": self.egov["dataset_uri"]})
        self._cache("getDatasetDetails.json", data)
        return data["data"]

    def terms_of_use(self, terms_id: int) -> dict:
        data = self._post("getTermsOfUseDetails", {"terms_id": terms_id})
        self._cache(f"getTermsOfUseDetails_{terms_id}.json", data)
        return data["data"]

    def list_resources(self) -> tuple[list[dict], int | None]:
        per_page = self.egov["records_per_page"]
        resources: list[dict] = []
        total = None
        page = 1
        while True:
            data = self._post(
                "listResources",
                {
                    "criteria": {"dataset_uri": self.egov["dataset_uri"]},
                    "records_per_page": per_page,
                    "page_number": page,
                },
            )
            self._cache(f"listResources_page{page}.json", data)
            batch = data.get("resources", [])
            total = data.get("total_records", total)
            resources.extend(batch)
            if not batch or total is None or len(resources) >= int(total) or page >= 100:
                break
            page += 1
        return resources, total

    def resource_metadata(self, uri: str) -> dict:
        data = self._post("getResourceMetadata", {"resource_uri": uri})
        return data["resource"]

    def resource_schema(self, uri: str) -> dict:
        return self._post("getResourceSchema", {"resource_uri": uri})

    def resource_data(self, uri: str) -> list:
        return self._post("getResourceData", {"resource_uri": uri}).get("data", [])

    def download_url(self, resource: dict) -> str:
        return self.egov["download_url_template"].format(uri=resource["uri"])

    def download(self, resource: dict) -> DownloadResult:
        url = self.download_url(resource)
        resp = self.http.request("GET", url)
        return DownloadResult(
            status=resp.status_code,
            content_type=resp.headers.get("Content-Type", ""),
            body=resp.content,
            headers={k: v for k, v in resp.headers.items() if k in ("Last-Modified", "ETag", "Content-Length")},
            url=url,
        )
