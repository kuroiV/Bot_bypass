import unittest

from resolver import (
    LinkResolver,
    ResolverError,
    identify_provider,
    inspect_html,
    normalize_url,
)


class URLValidationTests(unittest.TestCase):
    def test_adds_https(self):
        self.assertEqual(normalize_url("bit.ly/abc"), "https://bit.ly/abc")

    def test_rejects_local_ip(self):
        with self.assertRaises(ResolverError):
            normalize_url("http://127.0.0.1/")

    def test_rejects_credentials(self):
        with self.assertRaises(ResolverError):
            normalize_url("https://name:secret@bit.ly/path")

    def test_rejects_nonstandard_port(self):
        with self.assertRaises(ResolverError):
            normalize_url("https://bit.ly:8443/path")


class ProviderTests(unittest.TestCase):
    def test_bitly(self):
        self.assertEqual(identify_provider("https://bit.ly/abc")[0], "Bitly")

    def test_delta_get_key(self):
        self.assertEqual(
            identify_provider("https://delta.example/get-key")[1], "GET_KEY"
        )

    def test_delta_create_key(self):
        self.assertEqual(
            identify_provider("https://delta.example/create-key")[1], "CREATE_KEY"
        )


class HTMLInspectionTests(unittest.TestCase):
    def test_meta_refresh(self):
        body = b'<meta http-equiv="refresh" content="0;url=/next">'
        self.assertEqual(
            inspect_html(body, "https://site.test/start")[0],
            "https://site.test/next",
        )

    def test_human_gate(self):
        self.assertEqual(
            inspect_html(b"Please verify you are human", "https://site.test"),
            (None, "HUMAN_VERIFICATION_REQUIRED"),
        )

    def test_static_js_redirect(self):
        body = b'<script>window.location.href="/done"</script>'
        self.assertEqual(
            inspect_html(body, "https://site.test/start")[0],
            "https://site.test/done",
        )


class ResolverConfigTests(unittest.TestCase):
    def test_invalid_limits(self):
        with self.assertRaises(ValueError):
            LinkResolver(timeout=0)


if __name__ == "__main__":
    unittest.main()
