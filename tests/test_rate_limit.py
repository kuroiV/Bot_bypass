import unittest

from rate_limit import SlidingWindowRateLimiter


class SlidingWindowRateLimiterTests(unittest.TestCase):
    def test_allows_up_to_limit_then_blocks(self):
        now = [100.0]
        limiter = SlidingWindowRateLimiter(limit=2, window_seconds=10, clock=lambda: now[0])
        self.assertEqual(limiter.check(("guild", "user")), (True, 0))
        self.assertEqual(limiter.check(("guild", "user")), (True, 0))
        allowed, retry = limiter.check(("guild", "user"))
        self.assertFalse(allowed)
        self.assertEqual(retry, 10)

    def test_window_expiry_restores_capacity(self):
        now = [100.0]
        limiter = SlidingWindowRateLimiter(limit=1, window_seconds=10, clock=lambda: now[0])
        self.assertTrue(limiter.check("user")[0])
        now[0] = 111.0
        self.assertTrue(limiter.check("user")[0])

    def test_scopes_are_independent(self):
        limiter = SlidingWindowRateLimiter(limit=1, window_seconds=60, clock=lambda: 100.0)
        self.assertTrue(limiter.check(("guild-a", "user"))[0])
        self.assertTrue(limiter.check(("guild-b", "user"))[0])

    def test_periodic_cleanup_does_not_drop_first_event_after_expiry(self):
        now = [0.0]
        limiter = SlidingWindowRateLimiter(
            limit=1, window_seconds=10, clock=lambda: now[0]
        )
        self.assertTrue(limiter.check("target")[0])
        now[0] = 11.0
        # Trigger periodic cleanup on the target's next check (check 128).
        for index in range(126):
            self.assertTrue(limiter.check(f"other-{index}")[0])
        self.assertTrue(limiter.check("target")[0])
        allowed, retry = limiter.check("target")
        self.assertFalse(allowed)
        self.assertGreaterEqual(retry, 1)

    def test_new_keys_fail_closed_when_bucket_capacity_is_exhausted(self):
        now = [100.0]
        limiter = SlidingWindowRateLimiter(
            limit=2, window_seconds=10, clock=lambda: now[0]
        )
        limiter.MAX_TRACKED_KEYS = 2
        self.assertEqual(limiter.check("user-a"), (True, 0))
        self.assertEqual(limiter.check("user-b"), (True, 0))
        allowed, retry = limiter.check("user-c")
        self.assertFalse(allowed)
        self.assertEqual(retry, 10)
        self.assertEqual(len(limiter._events), 2)

    def test_capacity_recovers_after_expired_buckets_are_pruned(self):
        now = [100.0]
        limiter = SlidingWindowRateLimiter(
            limit=2, window_seconds=10, clock=lambda: now[0]
        )
        limiter.MAX_TRACKED_KEYS = 2
        self.assertTrue(limiter.check("user-a")[0])
        self.assertTrue(limiter.check("user-b")[0])
        now[0] = 111.0
        for index in range(125):
            limiter.check(f"cleanup-{index}")
        self.assertTrue(limiter.check("user-c")[0])

    def test_runtime_configuration_and_block_tracking(self):
        now = [100.0]
        limiter = SlidingWindowRateLimiter(limit=2, window_seconds=60, clock=lambda: now[0])
        limiter.configure(1, 30)
        self.assertEqual((limiter.limit, limiter.window_seconds), (1, 30))
        self.assertTrue(limiter.check(("guild-123456", "user-987654"))[0])
        allowed, retry = limiter.check(("guild-123456", "user-987654"))
        self.assertFalse(allowed)
        limiter.record_block(("guild-123456", "user-987654"), retry)
        event = limiter.blocked_snapshot()[0]
        self.assertEqual(event["user"], "•••7654")
        self.assertEqual(event["scope"], "Server 3456")
        self.assertNotIn("987654", str(event))

    def test_runtime_configuration_rejects_unsafe_values(self):
        limiter = SlidingWindowRateLimiter()
        with self.assertRaises(ValueError):
            limiter.configure(101, 60)
        with self.assertRaises(ValueError):
            limiter.configure(5, 2)
        for limit, window in ((1.5, 60), (True, 60), (5, 5.5), (5, False), ("5", 60)):
            with self.subTest(limit=limit, window=window):
                with self.assertRaises(ValueError):
                    limiter.configure(limit, window)

    def test_invalid_configuration(self):
        invalid = (
            {"limit": 0},
            {"limit": 101},
            {"limit": 0.5},
            {"limit": True},
            {"window_seconds": 4},
            {"window_seconds": 3601},
            {"window_seconds": 5.5},
        )
        for kwargs in invalid:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    SlidingWindowRateLimiter(**kwargs)


if __name__ == "__main__":
    unittest.main()
