"""Bounded in-memory tracking for currently running resolver requests."""
from __future__ import annotations

import time
import uuid
from urllib.parse import urlparse

from resolver import identify_provider


class RequestMonitor:
    """Expose safe request metadata without storing submitted URLs."""

    def __init__(self, max_active: int = 100):
        if type(max_active) is not int or max_active < 1 or max_active > 10000:
            raise ValueError("max_active must be an integer between 1 and 10000")
        self.max_active = max_active
        self._active: dict[str, dict] = {}

    def start(self, url: str) -> str:
        request_id = uuid.uuid4().hex[:12]
        try:
            provider, _ = identify_provider(url)
            host = (urlparse(url).hostname or "unknown").lower()
        except ValueError:
            provider, host = "Unknown", "unknown"
        if len(self._active) < self.max_active:
            self._active[request_id] = {
                "id": request_id,
                "provider": provider,
                "host": host[:120],
                "started_monotonic": time.monotonic(),
            }
        return request_id

    def finish(self, request_id: str) -> None:
        self._active.pop(request_id, None)

    def snapshot(self) -> list[dict]:
        now = time.monotonic()
        return [
            {
                "id": item["id"],
                "provider": item["provider"],
                "host": item["host"],
                "elapsed_ms": max(0, round((now - item["started_monotonic"]) * 1000)),
            }
            for item in sorted(self._active.values(), key=lambda x: x["started_monotonic"])
        ]
