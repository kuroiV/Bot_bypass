import unittest

from resolver import (
    LinkResolver,
    PublicOnlyResolver,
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

    def test_accepts_public_ipv6_literal(self):
        url = "https://[2606:4700:4700::1111]/"
        self.assertEqual(normalize_url(url), url)

    def test_rejects_non_public_ipv6_literals(self):
        for url in (
            "http://[::1]/",
            "http://[fe80::1]/",
            "http://[::ffff:127.0.0.1]/",
        ):
            with self.subTest(url=url):
                with self.assertRaises(ResolverError):
                    normalize_url(url)

    def test_rejects_credentials(self):
        with self.assertRaises(ResolverError):
            normalize_url("https://name:secret@bit.ly/path")

    def test_rejects_nonstandard_port(self):
        with self.assertRaises(ResolverError):
            normalize_url("https://bit.ly:8443/path")

    def test_rejects_control_characters(self):
        with self.assertRaisesRegex(ResolverError, "control characters"):
            normalize_url("https://bit.ly/a\nLocation: http://127.0.0.1")


class PublicOnlyResolverTests(unittest.IsolatedAsyncioTestCase):
    async def test_resolves_public_ipv4_and_deduplicates(self):
        from unittest.mock import AsyncMock, patch
        import socket

        loop = type("Loop", (), {})()
        loop.getaddrinfo = AsyncMock(return_value=[
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443)),
        ])
        with patch("asyncio.get_running_loop", return_value=loop):
            result = await PublicOnlyResolver().resolve("example.com", 443)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["host"], "8.8.8.8")

    async def test_rejects_mixed_public_and_private_dns_answers(self):
        from unittest.mock import AsyncMock, patch
        import socket

        loop = type("Loop", (), {})()
        loop.getaddrinfo = AsyncMock(return_value=[
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443)),
        ])
        with patch("asyncio.get_running_loop", return_value=loop):
            with self.assertRaisesRegex(OSError, "non-public"):
                await PublicOnlyResolver().resolve("mixed.example", 443)

    async def test_rejects_private_ipv6_dns_answer(self):
        from unittest.mock import AsyncMock, patch
        import socket

        loop = type("Loop", (), {})()
        loop.getaddrinfo = AsyncMock(return_value=[
            (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("::1", 443, 0, 0)),
        ])
        with patch("asyncio.get_running_loop", return_value=loop):
            with self.assertRaisesRegex(OSError, "non-public"):
                await PublicOnlyResolver().resolve("ipv6.example", 443)

    async def test_rejects_malformed_dns_address(self):
        from unittest.mock import AsyncMock, patch
        import socket

        loop = type("Loop", (), {})()
        loop.getaddrinfo = AsyncMock(return_value=[
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("not-an-ip", 443)),
        ])
        with patch("asyncio.get_running_loop", return_value=loop):
            with self.assertRaisesRegex(OSError, "invalid address"):
                await PublicOnlyResolver().resolve("malformed.example", 443)

    async def test_rejects_empty_dns_answer(self):
        from unittest.mock import AsyncMock, patch

        loop = type("Loop", (), {})()
        loop.getaddrinfo = AsyncMock(return_value=[])
        with patch("asyncio.get_running_loop", return_value=loop):
            with self.assertRaisesRegex(OSError, "No public IP"):
                await PublicOnlyResolver().resolve("empty.example", 443)

    async def test_dns_failure_is_sanitized(self):
        from unittest.mock import AsyncMock, patch

        loop = type("Loop", (), {})()
        loop.getaddrinfo = AsyncMock(side_effect=OSError("private resolver detail"))
        with patch("asyncio.get_running_loop", return_value=loop):
            with self.assertRaisesRegex(OSError, "DNS lookup failed"):
                await PublicOnlyResolver().resolve("bad.example", 443)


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
        for kwargs in (
            {"timeout": 0}, {"timeout": float("nan")},
            {"timeout": float("inf")}, {"timeout": True},
            {"timeout": 121}, {"max_redirects": -1},
            {"max_redirects": 1.5}, {"max_redirects": True},
            {"max_redirects": 21}, {"max_body_bytes": 1023},
            {"max_body_bytes": 1024.5}, {"max_body_bytes": True},
            {"max_body_bytes": 2 * 1024 * 1024 + 1},
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    LinkResolver(**kwargs)

    def test_total_resolution_deadline_is_enforced(self):
        import asyncio

        resolver = LinkResolver()
        resolver.MAX_TOTAL_SECONDS = 0.01

        cancelled = []

        async def slow_resolution(raw_url):
            try:
                await asyncio.sleep(1)
            finally:
                cancelled.append(True)

        resolver._resolve = slow_resolution

        async def scenario():
            with self.assertRaisesRegex(ResolverError, "total time limit"):
                await resolver.resolve("https://bit.ly/example")
            self.assertEqual(cancelled, [True])

        asyncio.run(scenario())

    def test_retry_count_is_bounded(self):
        with self.assertRaises(ValueError):
            LinkResolver(max_retries=6)

    def test_retry_after_is_capped(self):
        class Response:
            headers = {"Retry-After": "90"}
        self.assertEqual(LinkResolver._retry_delay(Response(), 0), 2.0)

    def test_retry_after_invalid_uses_backoff(self):
        class Response:
            headers = {"Retry-After": "not-a-number"}
        self.assertEqual(LinkResolver._retry_delay(Response(), 1), 0.5)


class ResolverRetryTests(unittest.IsolatedAsyncioTestCase):
    async def test_http_connector_uses_public_only_dns_resolution(self):
        from unittest.mock import patch
        from resolver import PublicOnlyResolver

        class Response:
            status = 200
            headers = {"Content-Type": "text/plain"}

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

        class Session:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            def get(self, *args, **kwargs):
                return Response()

        with patch("resolver.aiohttp.ClientSession", return_value=Session()), \
             patch("resolver.aiohttp.TCPConnector") as connector, \
             patch("resolver.aiohttp.ClientTimeout"):
            result = await LinkResolver().resolve("https://bit.ly/example")

        self.assertEqual(result.status, "RESOLVED")
        kwargs = connector.call_args.kwargs
        self.assertIsInstance(kwargs["resolver"], PublicOnlyResolver)
        self.assertFalse(kwargs["use_dns_cache"])

    async def test_retries_503_then_resolves(self):
        from unittest.mock import patch, AsyncMock

        class Response:
            def __init__(self, status, headers=None):
                self.status = status
                self.headers = headers or {}
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return False

        class Session:
            def __init__(self, *args, **kwargs):
                self.responses = [Response(503), Response(200)]
                self.calls = 0
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return False
            def get(self, *args, **kwargs):
                self.calls += 1
                return self.responses.pop(0)

        session = Session()
        resolver = LinkResolver(max_retries=2)
        with patch("resolver.aiohttp.ClientSession", return_value=session), patch("resolver.aiohttp.TCPConnector"), patch("resolver.aiohttp.ClientTimeout"), patch("resolver.asyncio.sleep", new_callable=AsyncMock) as sleep:
            result = await resolver.resolve("https://bit.ly/example")
        self.assertEqual(result.status, "RESOLVED")
        self.assertEqual(session.calls, 2)
        sleep.assert_awaited_once()

    async def test_http_redirect_to_private_ip_is_blocked_before_request(self):
        from unittest.mock import patch

        class Response:
            status = 302
            headers = {"Location": "http://127.0.0.1/admin"}
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return False

        class Session:
            def __init__(self, *args, **kwargs):
                self.calls = []
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return False
            def get(self, url, **kwargs):
                self.calls.append(url)
                return Response()

        session = Session()
        with patch("resolver.aiohttp.ClientSession", return_value=session), patch("resolver.aiohttp.TCPConnector"), patch("resolver.aiohttp.ClientTimeout"):
            with self.assertRaisesRegex(ResolverError, "Non-public IP"):
                await LinkResolver(max_retries=0).resolve("https://bit.ly/start")
        self.assertEqual(session.calls, ["https://bit.ly/start"])

    async def test_html_redirect_to_private_ip_is_blocked_before_request(self):
        from unittest.mock import patch

        class Content:
            async def iter_chunked(self, size):
                yield b'<meta http-equiv="refresh" content="0;url=http://10.0.0.1/private">'

        class Response:
            status = 200
            headers = {"Content-Type": "text/html"}
            content = Content()
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return False

        class Session:
            def __init__(self, *args, **kwargs):
                self.calls = []
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return False
            def get(self, url, **kwargs):
                self.calls.append(url)
                return Response()

        session = Session()
        with patch("resolver.aiohttp.ClientSession", return_value=session), patch("resolver.aiohttp.TCPConnector"), patch("resolver.aiohttp.ClientTimeout"):
            with self.assertRaisesRegex(ResolverError, "Non-public IP"):
                await LinkResolver(max_retries=0).resolve("https://bit.ly/start")
        self.assertEqual(session.calls, ["https://bit.ly/start"])

    async def test_http_redirect_to_private_ip_is_blocked_when_redirect_limit_is_zero(self):
        from unittest.mock import patch

        class Response:
            status = 302
            headers = {"Location": "http://127.0.0.1/admin"}
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return False

        class Session:
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return False
            def get(self, *args, **kwargs):
                return Response()

        with patch("resolver.aiohttp.ClientSession", return_value=Session()), patch("resolver.aiohttp.TCPConnector"), patch("resolver.aiohttp.ClientTimeout"):
            with self.assertRaisesRegex(ResolverError, "Non-public IP"):
                await LinkResolver(max_redirects=0, max_retries=0).resolve("https://bit.ly/start")

    async def test_html_redirect_to_private_ip_is_blocked_when_redirect_limit_is_zero(self):
        from unittest.mock import patch

        class Content:
            async def iter_chunked(self, size):
                yield b'<meta http-equiv="refresh" content="0;url=http://10.0.0.1/private">'

        class Response:
            status = 200
            headers = {"Content-Type": "text/html"}
            content = Content()
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return False

        class Session:
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return False
            def get(self, *args, **kwargs):
                return Response()

        with patch("resolver.aiohttp.ClientSession", return_value=Session()), patch("resolver.aiohttp.TCPConnector"), patch("resolver.aiohttp.ClientTimeout"):
            with self.assertRaisesRegex(ResolverError, "Non-public IP"):
                await LinkResolver(max_redirects=0, max_retries=0).resolve("https://bit.ly/start")

    async def test_http_self_redirect_is_reported_as_loop(self):
        from unittest.mock import patch

        class Response:
            status = 302
            headers = {"Location": "/start"}
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return False

        class Session:
            def __init__(self, *args, **kwargs):
                self.calls = []
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return False
            def get(self, url, **kwargs):
                self.calls.append(url)
                return Response()

        session = Session()
        with patch("resolver.aiohttp.ClientSession", return_value=session), patch("resolver.aiohttp.TCPConnector"), patch("resolver.aiohttp.ClientTimeout"):
            with self.assertRaisesRegex(ResolverError, "Redirect loop"):
                await LinkResolver(max_retries=0).resolve("https://bit.ly/start")
        self.assertEqual(session.calls, ["https://bit.ly/start"])

    async def test_html_self_redirect_is_reported_as_loop(self):
        from unittest.mock import patch

        class Content:
            async def iter_chunked(self, size):
                yield b'<meta http-equiv="refresh" content="0;url=/start">'

        class Response:
            status = 200
            headers = {"Content-Type": "text/html"}
            content = Content()
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return False

        class Session:
            def __init__(self, *args, **kwargs):
                self.calls = []
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return False
            def get(self, url, **kwargs):
                self.calls.append(url)
                return Response()

        session = Session()
        with patch("resolver.aiohttp.ClientSession", return_value=session), patch("resolver.aiohttp.TCPConnector"), patch("resolver.aiohttp.ClientTimeout"):
            with self.assertRaisesRegex(ResolverError, "Redirect loop"):
                await LinkResolver(max_retries=0).resolve("https://bit.ly/start")
        self.assertEqual(session.calls, ["https://bit.ly/start"])

    async def test_returns_http_429_after_retry_budget(self):
        from unittest.mock import patch, AsyncMock

        class Response:
            status = 429
            headers = {"Retry-After": "0"}
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return False

        class Session:
            def __init__(self, *args, **kwargs):
                self.calls = 0
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return False
            def get(self, *args, **kwargs):
                self.calls += 1
                return Response()

        session = Session()
        resolver = LinkResolver(max_retries=2)
        with patch("resolver.aiohttp.ClientSession", return_value=session), patch("resolver.aiohttp.TCPConnector"), patch("resolver.aiohttp.ClientTimeout"), patch("resolver.asyncio.sleep", new_callable=AsyncMock):
            result = await resolver.resolve("https://bit.ly/example")
        self.assertEqual(result.status, "HTTP_429")
        self.assertEqual(session.calls, 3)


    async def test_final_connection_error_is_sanitized(self):
        from unittest.mock import patch
        import aiohttp

        class Session:
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return False
            def get(self, *args, **kwargs):
                raise aiohttp.ClientOSError("sensitive low-level socket detail")

        with patch("resolver.aiohttp.ClientSession", return_value=Session()):
            with patch("resolver.aiohttp.TCPConnector"):
                with patch("resolver.aiohttp.ClientTimeout"):
                    with self.assertRaisesRegex(
                        ResolverError, "Network request failed after retries: ClientOSError"
                    ) as caught:
                        await LinkResolver(max_retries=0).resolve("https://bit.ly/example")

        self.assertNotIn("sensitive low-level socket detail", str(caught.exception))

    async def test_response_body_over_inspection_limit_fails_closed(self):
        class Content:
            async def iter_chunked(self, size):
                yield b"x" * 1025

        response = type("Response", (), {"content": Content()})()
        resolver = LinkResolver(max_body_bytes=1024)
        with self.assertRaisesRegex(ResolverError, "exceeds the 1024-byte inspection limit"):
            await resolver._read_limited(response)

    async def test_response_body_at_inspection_limit_is_accepted(self):
        class Content:
            async def iter_chunked(self, size):
                yield b"x" * 1024

        response = type("Response", (), {"content": Content()})()
        resolver = LinkResolver(max_body_bytes=1024)
        self.assertEqual(await resolver._read_limited(response), b"x" * 1024)

    async def test_retries_transient_connection_error_then_resolves(self):
        from unittest.mock import patch, AsyncMock

        class Response:
            status = 200
            headers = {"Content-Type": "text/plain"}
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return False

        class Session:
            def __init__(self, *args, **kwargs):
                self.calls = 0
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return False
            def get(self, *args, **kwargs):
                self.calls += 1
                if self.calls == 1:
                    raise __import__("aiohttp").ClientOSError("temporary connection failure")
                return Response()

        session = Session()
        with patch("resolver.aiohttp.ClientSession", return_value=session):
            with patch("resolver.aiohttp.TCPConnector"):
                with patch("resolver.aiohttp.ClientTimeout"):
                    with patch("resolver.asyncio.sleep", new_callable=AsyncMock) as sleep:
                        result = await LinkResolver(max_retries=1).resolve("https://bit.ly/example")

        self.assertEqual(result.status, "RESOLVED")
        self.assertEqual(session.calls, 2)
        sleep.assert_awaited_once_with(0.25)


if __name__ == "__main__":
    unittest.main()
