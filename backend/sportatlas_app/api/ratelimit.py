"""In-process, in-memory rate limit per client address.

Addresses are never logged and never written to disk; they live only in this dictionary and are
dropped as their windows expire. ``X-Forwarded-For`` is honoured only when the peer is the nginx
container.
"""

from __future__ import annotations

import socket
import threading
import time
from collections import deque


class RateLimiter:
    def __init__(self, per_minute: int, window_s: float = 60.0, max_clients: int = 10000):
        self.limit = per_minute
        self.window = window_s
        self.max_clients = max_clients
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, client: str, now: float | None = None) -> tuple[bool, int]:
        """Returns (allowed, seconds until a slot frees up)."""
        now = time.monotonic() if now is None else now
        with self._lock:
            q = self._hits.get(client)
            if q is None:
                if len(self._hits) >= self.max_clients:
                    self._purge(now)
                q = self._hits.setdefault(client, deque())
            while q and now - q[0] >= self.window:
                q.popleft()
            if len(q) >= self.limit:
                return False, max(1, int(self.window - (now - q[0])) + 1)
            q.append(now)
            return True, 0

    def _purge(self, now: float) -> None:
        for key in [k for k, q in self._hits.items() if not q or now - q[-1] >= self.window]:
            del self._hits[key]
        if len(self._hits) >= self.max_clients:
            self._hits.clear()


class TrustedProxies:
    """Resolves the configured proxy host names (the nginx container) and caches the answer briefly."""

    def __init__(self, hosts: tuple[str, ...], ttl_s: float = 30.0):
        self.hosts, self.ttl = hosts, ttl_s
        self._ips: set[str] = set()
        self._at = 0.0

    def ips(self) -> set[str]:
        now = time.monotonic()
        if now - self._at > self.ttl:
            found: set[str] = set()
            for host in self.hosts:
                try:
                    found |= {str(info[4][0]) for info in socket.getaddrinfo(host, None)}
                except OSError:
                    continue
            self._ips, self._at = found, now
        return self._ips

    def client_of(self, peer: str | None, forwarded_for: str | None) -> str:
        if peer and forwarded_for and peer in self.ips():
            return forwarded_for.split(",")[-1].strip() or peer
        return peer or "unknown"
