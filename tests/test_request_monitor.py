import unittest

from request_monitor import RequestMonitor


class RequestMonitorTests(unittest.TestCase):
    def test_tracks_provider_and_elapsed_without_original_url(self):
        monitor = RequestMonitor()
        request_id = monitor.start("https://bit.ly/example?secret=private")
        rows = monitor.snapshot()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], request_id)
        self.assertEqual(rows[0]["provider"], "Bitly")
        self.assertEqual(rows[0]["host"], "bit.ly")
        self.assertGreaterEqual(rows[0]["elapsed_ms"], 0)
        self.assertNotIn("secret", str(rows))
        monitor.finish(request_id)
        self.assertEqual(monitor.snapshot(), [])

    def test_tracking_is_bounded(self):
        monitor = RequestMonitor(max_active=1)
        first = monitor.start("https://tinyurl.com/first")
        monitor.start("https://bit.ly/second")
        rows = monitor.snapshot()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], first)
        self.assertEqual(rows[0]["provider"], "TinyURL")

    def test_invalid_capacity_is_rejected(self):
        for value in (0, -1, 1.5, True, "10", 10001):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    RequestMonitor(max_active=value)


if __name__ == "__main__":
    unittest.main()
