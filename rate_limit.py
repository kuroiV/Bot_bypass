"""Small in-memory sliding-window limiter for Discord commands."""
from __future__ import annotations

import time
from collections import defaultdict, deque


class SlidingWindowRateLimiter:
    MAX_TRACKED_KEYS = 10000

    def __init__(self, limit: int = 5, window_seconds: int = 60, clock=None):
        if (type(limit) is not int or type(window_seconds) is not int
                or not 1 <= limit <= 100 or not 5 <= window_seconds <= 3600):
            raise ValueError("Rate limit must be 1–100 and window 5–3600 seconds")
        self.limit = limit
        self.window_seconds = window_seconds
        self.clock = clock or time.monotonic
        self._events = defaultdict(deque)
        self._checks = 0
        self._blocked = deque(maxlen=100)

    def check(self, key) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        now = self.clock()
        cutoff = now - self.window_seconds

        self._checks += 1
        if self._checks % 128 == 0:
            stale = [
                item for item, events in self._events.items()
                if not events or events[-1] <= cutoff
            ]
            for item in stale:
                self._events.pop(item, None)

        # Bound memory when many distinct users/scopes send requests inside
        # one active window. Do not evict live buckets: that would reset their
        # rate limits. Unknown keys fail closed until capacity becomes available.
        if key not in self._events and len(self._events) >= self.MAX_TRACKED_KEYS:
            # A full table may consist entirely of expired buckets between
            # periodic sweeps; reclaim them before rejecting a new caller.
            stale = [
                item for item, events in self._events.items()
                if not events or events[-1] <= cutoff
            ]
            for item in stale:
                self._events.pop(item, None)
            if len(self._events) >= self.MAX_TRACKED_KEYS:
                return False, self.window_seconds

        # Fetch the bucket after cleanup so an expired bucket cannot become
        # detached from the mapping and silently lose this request's event.
        bucket = self._events[key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

        if len(bucket) >= self.limit:
            retry = max(1, int(bucket[0] + self.window_seconds - now + 0.999))
            return False, retry
        bucket.append(now)
        return True, 0

    def configure(self, limit: int, window_seconds: int):
        """Apply validated runtime limits to subsequent checks."""
        if (type(limit) is not int or type(window_seconds) is not int
                or not 1 <= limit <= 100 or not 5 <= window_seconds <= 3600):
            raise ValueError("Rate limit must be 1–100 and window 5–3600 seconds")
        self.limit = limit
        self.window_seconds = window_seconds
        # Prune events against the new window without granting extra capacity.
        cutoff = self.clock() - self.window_seconds
        for key, bucket in list(self._events.items()):
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if not bucket:
                self._events.pop(key, None)

    def record_block(self, key, retry_after: int):
        """Keep a bounded, privacy-conscious record of rejected requests."""
        scope, user_id = key if isinstance(key, tuple) and len(key) == 2 else ("unknown", str(key))
        raw = str(user_id)
        masked = ("•••" + raw[-4:]) if len(raw) > 4 else "•••"
        self._blocked.appendleft({
            "time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()),
            "scope": "DM" if scope == "dm" else "Server " + str(scope)[-4:],
            "user": masked,
            "retry_after": max(1, int(retry_after)),
        })

    def blocked_snapshot(self):
        return list(self._blocked)
