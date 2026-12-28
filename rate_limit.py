"""Small in-memory sliding-window limiter for Discord commands."""
from __future__ import annotations

import time
from collections import defaultdict, deque


class SlidingWindowRateLimiter:
    def __init__(self, limit: int = 5, window_seconds: int = 60, clock=None):
        if limit < 1 or window_seconds < 1:
            raise ValueError("Rate limit and window must be positive")
        self.limit = int(limit)
        self.window_seconds = int(window_seconds)
        self.clock = clock or time.monotonic
        self._events = defaultdict(deque)
        self._checks = 0

    def check(self, key) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        now = self.clock()
        bucket = self._events[key]
        cutoff = now - self.window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

        self._checks += 1
        if self._checks % 128 == 0:
            stale = [item for item, events in self._events.items() if not events or events[-1] <= cutoff]
            for item in stale:
                self._events.pop(item, None)

        if len(bucket) >= self.limit:
            retry = max(1, int(bucket[0] + self.window_seconds - now + 0.999))
            return False, retry
        bucket.append(now)
        return True, 0
