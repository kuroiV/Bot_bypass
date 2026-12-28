import unittest

from runtime_config import validate_runtime_config


class RuntimeConfigTests(unittest.TestCase):
    def valid(self):
        validate_runtime_config(
            timeout=12.0,
            max_redirects=10,
            max_retries=2,
            max_concurrent=4,
            rate_limit=5,
            rate_window=60,
        )

    def test_accepts_documented_defaults(self):
        self.valid()

    def test_rejects_non_finite_timeout(self):
        for timeout in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(timeout=timeout):
                with self.assertRaisesRegex(ValueError, "RESOLVE_TIMEOUT"):
                    validate_runtime_config(timeout=timeout, max_redirects=10,
                        max_retries=2, max_concurrent=4, rate_limit=5, rate_window=60)

    def test_rejects_out_of_range_limits(self):
        cases = (
            ("timeout", 1.0, "RESOLVE_TIMEOUT"),
            ("timeout", 46.0, "RESOLVE_TIMEOUT"),
            ("max_redirects", 0, "MAX_REDIRECTS"),
            ("max_redirects", 21, "MAX_REDIRECTS"),
            ("max_redirects", 1.5, "MAX_REDIRECTS"),
            ("max_retries", 6, "MAX_RETRIES"),
            ("max_retries", 2.5, "MAX_RETRIES"),
            ("max_concurrent", 33, "MAX_CONCURRENT_RESOLVES"),
            ("rate_limit", 0, "BYPASS_RATE_LIMIT"),
            ("rate_window", 3601, "BYPASS_RATE_WINDOW"),
        )
        defaults = dict(timeout=12.0, max_redirects=10, max_retries=2,
                        max_concurrent=4, rate_limit=5, rate_window=60)
        for field, value, message in cases:
            with self.subTest(field=field, value=value):
                values = dict(defaults)
                values[field] = value
                with self.assertRaisesRegex(ValueError, message):
                    validate_runtime_config(**values)

    def test_rejects_boolean_for_integer_limits(self):
        for field in ("max_redirects", "max_retries", "max_concurrent", "rate_limit", "rate_window"):
            with self.subTest(field=field):
                values = dict(timeout=12.0, max_redirects=10, max_retries=2,
                              max_concurrent=4, rate_limit=5, rate_window=60)
                values[field] = True
                with self.assertRaises(ValueError):
                    validate_runtime_config(**values)


if __name__ == "__main__":
    unittest.main()
