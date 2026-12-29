import asyncio
import base64
import os
import tempfile
import unittest
from unittest.mock import patch

from aiohttp.test_utils import make_mocked_request
from cryptography.fernet import Fernet

from dashboard import Dashboard


class Dummy:
    pass


class DummyStore:
    def __init__(self):
        self.cleared = False

    async def clear_history(self):
        self.cleared = True


class DashboardSecurityTests(unittest.TestCase):
    def make_dashboard(self, password, key):
        env = {
            "DASHBOARD_PASSWORD": password,
            "TOKEN_ENCRYPTION_KEY": key.decode(),
            "DASHBOARD_HOST": "127.0.0.1",
            "DASHBOARD_PORT": "8080",
            "DASHBOARD_ALLOW_REMOTE": "false",
        }
        with patch.dict(os.environ, env, clear=False):
            return Dashboard(Dummy(), Dummy())

    def test_remote_dashboard_binding_requires_explicit_opt_in(self):
        env = {
            "DASHBOARD_HOST": "0.0.0.0",
            "DASHBOARD_PORT": "8080",
            "DASHBOARD_ALLOW_REMOTE": "false",
        }
        with patch.dict(os.environ, env, clear=False):
            with self.assertRaisesRegex(ValueError, "DASHBOARD_ALLOW_REMOTE=true"):
                Dashboard(Dummy(), Dummy())

    def test_remote_dashboard_binding_accepts_explicit_opt_in(self):
        env = {
            "DASHBOARD_HOST": "0.0.0.0",
            "DASHBOARD_PORT": "8080",
            "DASHBOARD_ALLOW_REMOTE": "true",
            "DASHBOARD_TRUSTED_PROXY_IPS": "10.0.0.2,127.0.0.1",
        }
        with patch.dict(os.environ, env, clear=False):
            dashboard = Dashboard(Dummy(), Dummy())
            self.assertEqual(dashboard.host, "0.0.0.0")
            self.assertTrue(dashboard.remote_binding)
            self.assertEqual(
                {str(ip) for ip in dashboard.trusted_proxy_ips},
                {"10.0.0.2", "127.0.0.1"},
            )

    def test_dashboard_port_must_be_valid(self):
        for port in ("0", "65536", "not-a-port"):
            with self.subTest(port=port):
                env = {"DASHBOARD_HOST": "127.0.0.1", "DASHBOARD_PORT": port}
                with patch.dict(os.environ, env, clear=False):
                    with self.assertRaisesRegex(ValueError, "DASHBOARD_PORT"):
                        Dashboard(Dummy(), Dummy())

    def test_localhost_and_ipv6_loopback_need_no_remote_opt_in(self):
        for host in ("localhost", "::1", "127.0.0.1"):
            with self.subTest(host=host):
                env = {
                    "DASHBOARD_HOST": host,
                    "DASHBOARD_PORT": "8080",
                    "DASHBOARD_ALLOW_REMOTE": "false",
                }
                with patch.dict(os.environ, env, clear=False):
                    dashboard = Dashboard(Dummy(), Dummy())
                    self.assertEqual(dashboard.host, host)

    def test_dashboard_clear_history_resets_store(self):
        key = Fernet.generate_key()
        dashboard = self.make_dashboard("a-long-test-password", key)
        dashboard.store = DummyStore()

        async def scenario():
            from aiohttp.test_utils import make_mocked_request
            request = make_mocked_request("POST", "/api/history/clear")
            response = await dashboard.clear_history(request)
            self.assertEqual(response.status, 200)
            self.assertTrue(dashboard.store.cleared)

        asyncio.run(scenario())

    def test_forget_saved_token_deletes_encrypted_file(self):
        key = Fernet.generate_key()
        dashboard = self.make_dashboard("a-long-test-password", key)

        async def scenario():
            with tempfile.TemporaryDirectory() as directory:
                from aiohttp.test_utils import make_mocked_request
                dashboard.token_path = __import__("pathlib").Path(directory) / "discord-token.enc"
                dashboard.token_path.write_bytes(b"encrypted-token")
                request = make_mocked_request("POST", "/api/token/forget")
                response = await dashboard.forget_saved_token(request)
                self.assertEqual(response.status, 200)
                self.assertFalse(dashboard.token_path.exists())

        asyncio.run(scenario())

    def test_settings_reject_boolean_and_fractional_integer_limits(self):
        from unittest.mock import AsyncMock
        from aiohttp import web
        dashboard = self.make_dashboard("a-long-test-password", Fernet.generate_key())
        dashboard.resolver = type("Resolver", (), {"timeout": 12, "max_redirects": 10})()
        dashboard.rate_limiter = type("Limiter", (), {"limit": 5, "window_seconds": 60})()

        async def scenario():
            for payload in (
                {"max_redirects": True},
                {"max_redirects": 2.5},
                {"rate_limit": False},
                {"rate_window": 60.5},
                {"timeout": float("nan")},
                {"unexpected": "value"},
            ):
                request = type("Request", (), {"json": AsyncMock(return_value=payload)})()
                with self.subTest(payload=payload):
                    with self.assertRaises(web.HTTPBadRequest):
                        await dashboard.update_settings(request)

        asyncio.run(scenario())

    def test_dashboard_settings_change_writes_sanitized_audit_event(self):
        from unittest.mock import AsyncMock
        from rate_limit import SlidingWindowRateLimiter
        from access_control import AccessPolicy

        class StoreWithAudit:
            def __init__(self):
                self.settings = None
                self.audit = []
            async def set_settings(self, values):
                self.settings = values
            async def add_audit_event(self, actor, action, target, details):
                self.audit.append((actor, action, target, details))

        dashboard = self.make_dashboard("a-long-test-password", Fernet.generate_key())
        dashboard.store = StoreWithAudit()
        dashboard.access_policy = AccessPolicy()
        dashboard.rate_limiter = SlidingWindowRateLimiter(5, 60)
        dashboard.resolver = type("Resolver", (), {"timeout": 12, "max_redirects": 10})()

        async def scenario():
            request = type("Request", (), {
                "json": AsyncMock(return_value={
                    "timeout": 22, "max_redirects": 8,
                    "whitelist_users": ["12345678901234567"],
                }),
                "get": lambda self, key, default=None: "operator" if key == "dashboard_actor" else default,
            })()
            response = await dashboard.update_settings(request)
            self.assertEqual(response.status, 200)
            self.assertEqual(len(dashboard.store.audit), 1)
            actor, action, target, details = dashboard.store.audit[0]
            self.assertEqual(actor, "operator")
            self.assertEqual(action, "SETTINGS_UPDATED")
            self.assertIn("whitelist_users", details)
            self.assertNotIn("12345678901234567", details)

        asyncio.run(scenario())

    def test_dashboard_exposes_admin_audit_log(self):
        from dashboard import PAGE
        self.assertIn('id="auditrows"', PAGE)
        self.assertIn('id="auditsearch"', PAGE)
        self.assertIn('id="auditfilter"', PAGE)
        self.assertIn("async function loadAudit()", PAGE)
        self.assertIn("function exportAudit()", PAGE)
        self.assertIn("/api/audit", PAGE)

    def test_shutdown_audit_supports_system_actor_without_request(self):
        class StoreWithAudit:
            def __init__(self):
                self.events = []
            async def add_audit_event(self, *args):
                self.events.append(args)

        dashboard = self.make_dashboard("a-long-test-password", Fernet.generate_key())
        dashboard.store = StoreWithAudit()

        async def scenario():
            await dashboard._audit(None, "BOT_SHUTDOWN", "discord-bot", "Process shutdown.")
            self.assertEqual(dashboard.store.events[0][0], "system")
            self.assertEqual(dashboard.store.events[0][1], "BOT_SHUTDOWN")

        asyncio.run(scenario())

    def test_connect_rejects_invalid_discord_token_without_persisting_it(self):
        from unittest.mock import AsyncMock, patch
        from aiohttp import web
        import discord

        dashboard = self.make_dashboard("a-long-test-password", Fernet.generate_key())

        async def scenario():
            with tempfile.TemporaryDirectory() as directory:
                dashboard.token_path = __import__("pathlib").Path(directory) / "discord-token.enc"
                request = type("Request", (), {
                    "json": AsyncMock(return_value={"token": "x" * 60}),
                })()
                with patch.object(
                    dashboard, "_start_bot",
                    new=AsyncMock(side_effect=discord.LoginFailure("invalid token")),
                ):
                    with self.assertRaises(web.HTTPUnauthorized):
                        await dashboard.connect(request)
                self.assertFalse(dashboard.token_path.exists())
                self.assertEqual(dashboard.last_error, "Discord rejected the bot token.")

        asyncio.run(scenario())

    def test_connect_reports_gateway_failure_without_persisting_token(self):
        from unittest.mock import AsyncMock, patch
        from aiohttp import web

        dashboard = self.make_dashboard("a-long-test-password", Fernet.generate_key())

        async def scenario():
            with tempfile.TemporaryDirectory() as directory:
                dashboard.token_path = __import__("pathlib").Path(directory) / "discord-token.enc"
                request = type("Request", (), {
                    "json": AsyncMock(return_value={"token": "x" * 60}),
                })()
                with patch.object(
                    dashboard, "_start_bot",
                    new=AsyncMock(side_effect=OSError("gateway unavailable")),
                ):
                    with self.assertRaises(web.HTTPBadGateway):
                        await dashboard.connect(request)
                self.assertFalse(dashboard.token_path.exists())
                self.assertIn("OSError", dashboard.last_error)
                self.assertIn("gateway unavailable", dashboard.last_error)

        asyncio.run(scenario())

    def test_connect_rolls_back_gateway_when_encrypted_token_cannot_be_saved(self):
        from unittest.mock import AsyncMock, patch
        from aiohttp import web

        dashboard = self.make_dashboard("a-long-test-password", Fernet.generate_key())

        async def scenario():
            request = type("Request", (), {
                "json": AsyncMock(return_value={"token": "x" * 60}),
            })()
            with patch.object(dashboard, "_start_bot", new=AsyncMock(return_value=True)) as start:
                with patch.object(dashboard, "_save_encrypted_token", side_effect=OSError("disk full")):
                    with patch.object(dashboard, "_disconnect_bot_locked", new=AsyncMock()) as rollback:
                        with self.assertRaises(web.HTTPInternalServerError):
                            await dashboard.connect(request)
            start.assert_awaited_once()
            rollback.assert_awaited_once()
            self.assertIn("could not be saved", dashboard.last_error.lower())

        asyncio.run(scenario())

    def test_dashboard_records_unexpected_bot_task_exit(self):
        key = Fernet.generate_key()
        dashboard = self.make_dashboard("a-long-test-password", key)

        async def scenario():
            async def fail():
                raise RuntimeError("gateway crashed")
            task = asyncio.create_task(fail())
            with self.assertRaises(RuntimeError):
                await task
            dashboard._bot_task_finished(task)
            self.assertIn("RuntimeError", dashboard.last_error)
            self.assertIn("gateway crashed", dashboard.last_error)

        asyncio.run(scenario())

    def test_unexpected_bot_exit_clears_uptime(self):
        dashboard = self.make_dashboard("a-long-test-password", Fernet.generate_key())
        dashboard.started_at = 123.0

        async def scenario():
            async def fail():
                raise RuntimeError("gateway crashed")
            task = asyncio.create_task(fail())
            with self.assertRaises(RuntimeError):
                await task
            dashboard._bot_task_finished(task)
            self.assertIsNone(dashboard.started_at)
            self.assertIn("gateway crashed", dashboard.last_error)

        asyncio.run(scenario())

    def test_cancelled_bot_task_clears_uptime(self):
        dashboard = self.make_dashboard("a-long-test-password", Fernet.generate_key())
        dashboard.started_at = 123.0

        async def scenario():
            async def wait_forever():
                await asyncio.Event().wait()
            task = asyncio.create_task(wait_forever())
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            dashboard._bot_task_finished(task)
            self.assertIsNone(dashboard.started_at)
            self.assertEqual(
                dashboard.last_error, "Discord bot task was cancelled."
            )

        asyncio.run(scenario())

    def test_disconnect_cancels_bot_task_when_client_close_fails(self):
        class FakeBot:
            def is_closed(self):
                return False
            async def close(self):
                raise OSError("gateway close failed")

        dashboard = self.make_dashboard("a-long-test-password", Fernet.generate_key())
        dashboard.bot = FakeBot()

        async def scenario():
            async def wait_forever():
                await asyncio.Event().wait()
            dashboard.bot_task = asyncio.create_task(wait_forever())
            await dashboard._disconnect_bot_locked()
            self.assertTrue(dashboard.bot_task.done())
            self.assertTrue(dashboard.bot_task.cancelled())
            self.assertTrue(dashboard.bot_was_closed)
            self.assertIsNone(dashboard.started_at)

        asyncio.run(scenario())

    def test_disconnect_closes_client_after_bot_task_already_exited(self):
        class FakeBot:
            def __init__(self):
                self.closed = False
                self.close_calls = 0
            def is_closed(self):
                return self.closed
            async def close(self):
                self.close_calls += 1
                self.closed = True

        dashboard = self.make_dashboard("a-long-test-password", Fernet.generate_key())
        fake = FakeBot()
        dashboard.bot = fake

        async def scenario():
            async def finished():
                return None
            dashboard.bot_task = asyncio.create_task(finished())
            await dashboard.bot_task
            await dashboard._disconnect_bot_locked()
            self.assertTrue(fake.closed)
            self.assertEqual(fake.close_calls, 1)
            self.assertTrue(dashboard.bot_was_closed)

        asyncio.run(scenario())

    def test_update_resolver_settings_validates_and_applies_values(self):
        from unittest.mock import AsyncMock
        class Resolver:
            timeout = 12
            max_redirects = 10
        dashboard = self.make_dashboard("a-long-test-password", Fernet.generate_key())
        dashboard.resolver = Resolver()

        async def scenario():
            request = type("Request", (), {"json": AsyncMock(return_value={"timeout": 20, "max_redirects": 15})})()
            response = await dashboard.update_settings(request)
            self.assertEqual(response.status, 200)
            self.assertEqual(dashboard.resolver.timeout, 20)
            self.assertEqual(dashboard.resolver.max_redirects, 15)

            bad = type("Request", (), {"json": AsyncMock(return_value={"timeout": 90, "max_redirects": 15})})()
            with self.assertRaises(web.HTTPBadRequest):
                await dashboard.update_settings(bad)

        from aiohttp import web
        asyncio.run(scenario())

    def test_dashboard_exposes_provider_performance_panel(self):
        from dashboard import PAGE
        self.assertIn('id="providerrows"', PAGE)
        self.assertIn('id="healthrows"', PAGE)
        self.assertIn('Provider health · last 24 hours', PAGE)
        self.assertIn('id="activerequests"', PAGE)
        self.assertIn('id="activecount"', PAGE)
        self.assertIn('renderActiveRequests(d.active_requests)', PAGE)
        self.assertIn('id="avgduration"', PAGE)
        self.assertIn('function renderProviders(stats)', PAGE)
        self.assertIn('renderProviders(d.stats)', PAGE)
        self.assertIn('stats?.provider_health', PAGE)

    def test_dashboard_exposes_runtime_settings_form(self):
        from dashboard import PAGE
        self.assertIn('id="settingtimeout"', PAGE)
        self.assertIn('id="settingredirects"', PAGE)
        self.assertIn("saveResolverSettings()", PAGE)
        self.assertIn("'/api/settings'", PAGE)

    def test_dashboard_rate_limit_settings_apply_and_persist(self):
        from rate_limit import SlidingWindowRateLimiter

        class StoreWithSettings:
            def __init__(self):
                self.values = None
            async def set_settings(self, values):
                self.values = values

        dashboard = self.make_dashboard("a-long-test-password", Fernet.generate_key())
        dashboard.resolver = type("Resolver", (), {"timeout": 12, "max_redirects": 10})()
        dashboard.rate_limiter = SlidingWindowRateLimiter(5, 60)
        dashboard.store = StoreWithSettings()

        async def scenario():
            request = type("Request", (), {
                "json": __import__("unittest.mock", fromlist=["AsyncMock"]).AsyncMock(
                    return_value={
                        "timeout": 20, "max_redirects": 15,
                        "rate_limit": 9, "rate_window": 120,
                    }
                )
            })()
            response = await dashboard.update_settings(request)
            self.assertEqual(response.status, 200)
            self.assertEqual(dashboard.rate_limiter.limit, 9)
            self.assertEqual(dashboard.rate_limiter.window_seconds, 120)
            self.assertEqual(dashboard.store.values["rate_limit"], 9)
            self.assertEqual(dashboard.store.values["rate_window"], 120)

            bad = type("Request", (), {
                "json": __import__("unittest.mock", fromlist=["AsyncMock"]).AsyncMock(
                    return_value={"rate_limit": 101, "rate_window": 120}
                )
            })()
            from aiohttp import web
            with self.assertRaises(web.HTTPBadRequest):
                await dashboard.update_settings(bad)

        asyncio.run(scenario())

    def test_dashboard_access_policy_applies_and_persists(self):
        from access_control import AccessPolicy
        from unittest.mock import AsyncMock

        class StoreWithSettings:
            def __init__(self):
                self.values = None
            async def set_settings(self, values):
                self.values = values

        dashboard = self.make_dashboard("a-long-test-password", Fernet.generate_key())
        dashboard.access_policy = AccessPolicy()
        dashboard.store = StoreWithSettings()

        async def scenario():
            request = type("Request", (), {
                "json": AsyncMock(return_value={
                    "whitelist_users": ["12345678901234567"],
                    "whitelist_guilds": ["22345678901234567"],
                    "blacklist_users": ["32345678901234567"],
                    "blacklist_guilds": ["42345678901234567"],
                })
            })()
            response = await dashboard.update_settings(request)
            self.assertEqual(response.status, 200)
            self.assertEqual(dashboard.access_policy.decision("12345678901234567"), "ALLOW_USER")
            self.assertEqual(dashboard.access_policy.decision("32345678901234567"), "DENY_USER")
            self.assertEqual(dashboard.access_policy.decision("99999999999999999", "42345678901234567"), "DENY_GUILD")
            self.assertEqual(json.loads(dashboard.store.values["whitelist_users"]), ["12345678901234567"])

            bad = type("Request", (), {
                "json": AsyncMock(return_value={"blacklist_users": ["invalid-id"]})
            })()
            from aiohttp import web
            with self.assertRaises(web.HTTPBadRequest):
                await dashboard.update_settings(bad)

        import json
        asyncio.run(scenario())

    def test_dashboard_exposes_access_control_editor(self):
        from dashboard import PAGE
        self.assertIn('id="allowusers"', PAGE)
        self.assertIn('id="allowguilds"', PAGE)
        self.assertIn('id="denyusers"', PAGE)
        self.assertIn('id="denyguilds"', PAGE)
        self.assertIn("saveAccessPolicy()", PAGE)
        self.assertIn("whitelist_users", PAGE)
        self.assertIn("blacklist_guilds", PAGE)

    def test_dashboard_exposes_rate_limit_manager(self):
        from dashboard import PAGE
        self.assertIn('id="ratelimit"', PAGE)
        self.assertIn('id="ratewindow"', PAGE)
        self.assertIn('id="blockedrows"', PAGE)
        self.assertIn("saveResolverSettings()", PAGE)
        self.assertIn("rate_window=Number", PAGE)
        self.assertIn("d.rate_limited", PAGE)

    def test_dashboard_exposes_monitoring_severity_filter(self):
        from dashboard import PAGE
        self.assertIn('id="loglevel"', PAGE)
        self.assertIn('function renderLogs()', PAGE)
        self.assertIn('eventItems=Array.isArray(d.events)?d.events:[];renderLogs()', PAGE)

    def test_dashboard_exposes_forget_token_control(self):
        from dashboard import PAGE
        self.assertIn('forgetSavedToken()', PAGE)
        self.assertIn('Forget Saved Token', PAGE)
        self.assertIn('/api/token/forget', PAGE)

    def test_history_page_includes_search_and_safe_csv_export(self):
        from dashboard import PAGE
        self.assertIn('historysearch', PAGE)
        self.assertIn('function renderHistory()', PAGE)
        self.assertIn('function exportHistory()', PAGE)
        self.assertIn('const safe=v=>', PAGE)
        self.assertIn('s.replace(/', PAGE)

    def test_saved_token_write_is_atomic_private_and_replaces_symlink(self):
        import os
        import pathlib
        import stat

        dashboard = self.make_dashboard("a-long-test-password", Fernet.generate_key())

        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            target = root / "outside.txt"
            target.write_bytes(b"do-not-overwrite")
            dashboard.token_path = root / "discord-token.enc"
            try:
                dashboard.token_path.symlink_to(target)
            except (OSError, NotImplementedError):
                self.skipTest("Symlinks are unavailable on this platform")

            dashboard._save_encrypted_token(b"encrypted-secret")

            self.assertFalse(dashboard.token_path.is_symlink())
            self.assertEqual(dashboard.token_path.read_bytes(), b"encrypted-secret")
            self.assertEqual(target.read_bytes(), b"do-not-overwrite")
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(dashboard.token_path.stat().st_mode), 0o600)
            self.assertEqual(list(root.glob("*.tmp")), [])

    def test_saved_token_write_creates_parent_directory(self):
        import pathlib

        dashboard = self.make_dashboard("a-long-test-password", Fernet.generate_key())
        with tempfile.TemporaryDirectory() as directory:
            dashboard.token_path = pathlib.Path(directory) / "nested" / "token.enc"
            dashboard._save_encrypted_token(b"encrypted")
            self.assertEqual(dashboard.token_path.read_bytes(), b"encrypted")
            self.assertEqual(dashboard.token_path.parent.exists(), True)

    def test_fernet_key_is_accepted(self):
        key = Fernet.generate_key()
        dashboard = self.make_dashboard("a-long-test-password", key)
        encrypted = dashboard._fernet().encrypt(b"bot-token")
        self.assertEqual(dashboard._fernet().decrypt(encrypted), b"bot-token")

    def test_authentication_rejects_short_dashboard_password(self):
        dashboard = self.make_dashboard("short-pass", Fernet.generate_key())

        async def scenario():
            request = make_mocked_request("GET", "/")
            async def handler(_request):
                self.fail("Handler must not run with a weak dashboard password")
            response = await dashboard.auth_middleware(request, handler)
            self.assertEqual(response.status, 503)
            self.assertIn("at least 16 characters", response.text)

        asyncio.run(scenario())

    def test_auth_failure_responses_include_security_headers(self):
        from aiohttp.test_utils import make_mocked_request

        dashboard = self.make_dashboard("a-long-test-password", Fernet.generate_key())

        async def scenario():
            request = make_mocked_request("GET", "/")
            async def handler(_request):
                self.fail("Unauthenticated request must not reach the handler")
            response = await dashboard.auth_middleware(request, handler)
            self.assertEqual(response.status, 401)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
            self.assertEqual(response.headers["X-Frame-Options"], "DENY")
            self.assertEqual(response.headers["Referrer-Policy"], "no-referrer")
            self.assertIn("frame-ancestors 'none'", response.headers["Content-Security-Policy"])

        asyncio.run(scenario())

    def test_authentication_accepts_correct_password(self):
        key = Fernet.generate_key()
        dashboard = self.make_dashboard("a-long-test-password", key)

        async def scenario():
            credential = base64.b64encode(b"admin:a-long-test-password").decode()
            request = make_mocked_request(
                "GET", "/", headers={"Authorization": "Basic " + credential}
            )

            async def handler(_request):
                from aiohttp import web
                return web.Response(text="ok")

            response = await dashboard.auth_middleware(request, handler)
            self.assertEqual(response.status, 200)

        asyncio.run(scenario())


    def test_remote_dashboard_requires_trusted_https_proxy(self):
        key = Fernet.generate_key()
        env = {
            "DASHBOARD_PASSWORD": "a-long-test-password",
            "TOKEN_ENCRYPTION_KEY": key.decode(),
            "DASHBOARD_HOST": "0.0.0.0",
            "DASHBOARD_PORT": "8080",
            "DASHBOARD_ALLOW_REMOTE": "true",
            "DASHBOARD_TRUSTED_PROXY_IPS": "10.0.0.2",
        }
        with patch.dict(os.environ, env, clear=False):
            dashboard = Dashboard(Dummy(), Dummy())

        class Request:
            def __init__(
                self, remote, forwarded_proto,
                forwarded_for="203.0.113.10",
                password="a-long-test-password",
            ):
                self.remote = remote
                self.headers = {
                    "Authorization": "Basic " + base64.b64encode(
                        ("admin:" + password).encode()
                    ).decode(),
                    "X-Forwarded-Proto": forwarded_proto,
                    "X-Forwarded-For": forwarded_for,
                }
                self.method = "GET"
                self.host = "dashboard.example"
                self.state = {}

            def __setitem__(self, key, value):
                self.state[key] = value

        async def scenario():
            from aiohttp import web

            async def handler(_request):
                return web.Response(text="ok")

            for remote, forwarded_proto in (
                ("10.0.0.3", "https"),
                ("10.0.0.2", "http"),
            ):
                request = Request(remote, forwarded_proto)

                async def rejected_handler(_request):
                    self.fail("Untrusted proxy request reached handler")

                response = await dashboard.auth_middleware(request, rejected_handler)
                self.assertEqual(response.status, 403)

            trusted_request = Request("10.0.0.2", "https")
            response = await dashboard.auth_middleware(trusted_request, handler)
            self.assertEqual(response.status, 200)

            missing_forwarded_ip = Request("10.0.0.2", "https")
            missing_forwarded_ip.headers.pop("X-Forwarded-For")
            response = await dashboard.auth_middleware(
                missing_forwarded_ip, rejected_handler
            )
            self.assertEqual(response.status, 403)

            bad_credentials = Request(
                "10.0.0.2", "https",
                forwarded_for="198.51.100.23",
                password="wrong-password",
            )
            response = await dashboard.auth_middleware(
                bad_credentials, rejected_handler
            )
            self.assertEqual(response.status, 401)
            self.assertIn("198.51.100.23", dashboard.auth_failures)
            self.assertNotIn("10.0.0.2", dashboard.auth_failures)

        asyncio.run(scenario())

    def test_local_https_proxy_uses_forwarded_client_ip_for_lockouts(self):
        dashboard = self.make_dashboard(
            "a-long-test-password", Fernet.generate_key()
        )

        async def scenario():
            credential = base64.b64encode(b"admin:wrong-password").decode()
            class Request:
                remote = "127.0.0.1"
                method = "GET"
                host = "dashboard.example"

                def __init__(self):
                    self.headers = {
                        "Authorization": "Basic " + credential,
                        "X-Forwarded-Proto": "https",
                        "X-Forwarded-For": "198.51.100.42",
                    }

                def __setitem__(self, key, value):
                    setattr(self, key, value)

            request = Request()

            async def handler(_request):
                self.fail("Invalid credentials must not reach the handler")

            response = await dashboard.auth_middleware(request, handler)
            self.assertEqual(response.status, 401)
            self.assertIn("198.51.100.42", dashboard.auth_failures)
            self.assertNotIn("127.0.0.1", dashboard.auth_failures)

        asyncio.run(scenario())

    def test_remote_dashboard_rejects_invalid_trusted_proxy_ip(self):
        env = {
            "DASHBOARD_HOST": "0.0.0.0",
            "DASHBOARD_ALLOW_REMOTE": "true",
            "DASHBOARD_TRUSTED_PROXY_IPS": "proxy.internal",
        }
        with patch.dict(os.environ, env, clear=False):
            with self.assertRaisesRegex(ValueError, "comma-separated list of IP addresses"):
                Dashboard(Dummy(), Dummy())

    def test_authentication_supports_unicode_passwords(self):
        password = "пароль-для-dashboard-2026"
        dashboard = self.make_dashboard(password, Fernet.generate_key())

        async def scenario():
            from aiohttp import web

            credential = base64.b64encode(
                ("admin:" + password).encode("utf-8")
            ).decode()
            request = make_mocked_request(
                "GET", "/", headers={"Authorization": "Basic " + credential}
            )

            async def handler(_request):
                return web.Response(text="ok")

            response = await dashboard.auth_middleware(request, handler)
            self.assertEqual(response.status, 200)

        asyncio.run(scenario())

    def test_authentication_rejects_cross_origin_post(self):
        key = Fernet.generate_key()
        dashboard = self.make_dashboard("a-long-test-password", key)

        async def scenario():
            credential = base64.b64encode(b"admin:a-long-test-password").decode()
            request = make_mocked_request(
                "POST", "/api/connect",
                headers={
                    "Authorization": "Basic " + credential,
                    "Origin": "https://attacker.example",
                },
            )

            async def handler(_request):
                self.fail("Handler must not run for a cross-origin request")

            response = await dashboard.auth_middleware(request, handler)
            self.assertEqual(response.status, 403)

        asyncio.run(scenario())

    def test_authentication_rejects_malformed_origin_without_crashing(self):
        key = Fernet.generate_key()
        dashboard = self.make_dashboard("a-long-test-password", key)

        async def scenario():
            credential = base64.b64encode(
                b"admin:a-long-test-password"
            ).decode()
            request = make_mocked_request(
                "POST", "/api/connect",
                headers={
                    "Authorization": "Basic " + credential,
                    "Origin": "https://[",
                },
            )

            async def handler(_request):
                self.fail("Handler must not run for a malformed Origin header")

            response = await dashboard.auth_middleware(request, handler)
            self.assertEqual(response.status, 403)

        asyncio.run(scenario())

    def test_authentication_rejects_origin_with_path_query_fragment_or_userinfo(self):
        key = Fernet.generate_key()
        dashboard = self.make_dashboard("a-long-test-password", key)

        async def scenario():
            credential = base64.b64encode(b"admin:a-long-test-password").decode()
            invalid_origins = (
                "http://localhost/path",
                "http://localhost?next=/",
                "http://localhost#fragment",
                "http://admin@localhost",
            )
            for origin in invalid_origins:
                with self.subTest(origin=origin):
                    request = make_mocked_request(
                        "POST", "/api/connect",
                        headers={
                            "Authorization": "Basic " + credential,
                            "Origin": origin,
                        },
                    )

                    async def handler(_request):
                        self.fail("Handler must not run for a non-origin URL")

                    response = await dashboard.auth_middleware(request, handler)
                    self.assertEqual(response.status, 403)

        asyncio.run(scenario())

    def test_authentication_rejects_mutation_without_origin_metadata(self):
        key = Fernet.generate_key()
        dashboard = self.make_dashboard("a-long-test-password", key)

        async def scenario():
            credential = base64.b64encode(b"admin:a-long-test-password").decode()
            request = make_mocked_request(
                "POST", "/api/connect",
                headers={"Authorization": "Basic " + credential},
            )

            async def handler(_request):
                self.fail("Handler must not run when request origin cannot be verified")

            response = await dashboard.auth_middleware(request, handler)
            self.assertEqual(response.status, 403)

        asyncio.run(scenario())

    def test_authentication_accepts_matching_origin_header(self):
        dashboard = self.make_dashboard("a-long-test-password", Fernet.generate_key())

        async def scenario():
            credential = base64.b64encode(b"admin:a-long-test-password").decode()
            request = make_mocked_request(
                "POST", "/api/connect",
                headers={
                    "Authorization": "Basic " + credential,
                    "Host": "dashboard.example",
                    "Origin": "https://dashboard.example",
                },
            )

            async def handler(_request):
                from aiohttp import web
                return web.Response(text="ok")

            response = await dashboard.auth_middleware(request, handler)
            self.assertEqual(response.status, 200)

        asyncio.run(scenario())

    def test_authentication_accepts_verified_same_origin_fetch(self):
        key = Fernet.generate_key()
        dashboard = self.make_dashboard("a-long-test-password", key)

        async def scenario():
            credential = base64.b64encode(b"admin:a-long-test-password").decode()
            request = make_mocked_request(
                "POST", "/api/connect",
                headers={
                    "Authorization": "Basic " + credential,
                    "Sec-Fetch-Site": "same-origin",
                },
            )

            async def handler(_request):
                from aiohttp import web
                return web.Response(text="ok")

            response = await dashboard.auth_middleware(request, handler)
            self.assertEqual(response.status, 200)

        asyncio.run(scenario())

    def test_handler_errors_keep_dashboard_security_headers(self):
        dashboard = self.make_dashboard("a-long-test-password", Fernet.generate_key())

        async def scenario():
            credential = base64.b64encode(b"admin:a-long-test-password").decode()
            request = make_mocked_request(
                "GET", "/",
                headers={"Authorization": "Basic " + credential},
            )

            async def handler(_request):
                raise RuntimeError("sensitive internal detail")

            response = await dashboard.auth_middleware(request, handler)
            self.assertEqual(response.status, 500)
            self.assertEqual(response.text, "Internal server error.")
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
            self.assertEqual(response.headers["X-Frame-Options"], "DENY")
            self.assertEqual(response.headers["Referrer-Policy"], "no-referrer")
            self.assertIn("frame-ancestors 'none'", response.headers["Content-Security-Policy"])

        asyncio.run(scenario())

    def test_authentication_adds_security_headers(self):
        key = Fernet.generate_key()
        dashboard = self.make_dashboard("a-long-test-password", key)

        async def scenario():
            credential = base64.b64encode(b"admin:a-long-test-password").decode()
            request = make_mocked_request(
                "GET", "/", headers={"Authorization": "Basic " + credential}
            )

            async def handler(_request):
                from aiohttp import web
                return web.Response(text="ok")

            response = await dashboard.auth_middleware(request, handler)
            self.assertEqual(response.headers["X-Frame-Options"], "DENY")
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertIn("frame-ancestors 'none'", response.headers["Content-Security-Policy"])

        asyncio.run(scenario())

    def test_authentication_locks_out_after_five_failed_attempts(self):
        key = Fernet.generate_key()
        dashboard = self.make_dashboard("a-long-test-password", key)

        async def scenario():
            credential = base64.b64encode(b"admin:wrong-password").decode()
            for _ in range(5):
                request = make_mocked_request(
                    "GET", "/", headers={"Authorization": "Basic " + credential} ,
                )
                async def handler(_request):
                    self.fail("Handler must not run for invalid credentials")
                response = await dashboard.auth_middleware(request, handler)
            self.assertEqual(response.status, 429)
            request = make_mocked_request("GET", "/")
            response = await dashboard.auth_middleware(request, handler)
            self.assertEqual(response.status, 429)

        asyncio.run(scenario())

    def test_auth_failure_table_is_bounded_and_expired_entries_are_pruned(self):
        dashboard = self.make_dashboard("a-long-test-password", Fernet.generate_key())
        dashboard.auth_failures = {
            f"client-{i}": (2, 10.0) for i in range(2050)
        }
        dashboard.auth_last_seen = {f"client-{i}": 0.0 for i in range(2050)}
        dashboard._prune_auth_failures(now=901.0)
        self.assertEqual(dashboard.auth_failures, {})
        dashboard.auth_failures = {
            f"locked-{i}": (0, 1000.0) for i in range(2050)
        }
        dashboard.auth_last_seen = {f"locked-{i}": 0.0 for i in range(2050)}
        dashboard._prune_auth_failures(now=901.0)
        self.assertEqual(len(dashboard.auth_failures), 2050)
        dashboard.auth_failures["expired"] = (2, 1.0)
        dashboard.auth_last_seen["expired"] = 0.0
        dashboard._prune_auth_failures(now=901.0)
        self.assertNotIn("expired", dashboard.auth_failures)

    def test_authentication_rejects_wrong_password(self):
        key = Fernet.generate_key()
        dashboard = self.make_dashboard("a-long-test-password", key)

        async def scenario():
            credential = base64.b64encode(b"admin:wrong-password").decode()
            request = make_mocked_request(
                "GET", "/", headers={"Authorization": "Basic " + credential}
            )

            async def handler(_request):
                self.fail("Handler must not run for invalid credentials")

            response = await dashboard.auth_middleware(request, handler)
            self.assertEqual(response.status, 401)

        asyncio.run(scenario())


    def test_configuration_export_contains_settings_but_no_secrets(self):
        import json
        from aiohttp.test_utils import make_mocked_request
        from access_control import AccessPolicy

        class StoreWithSettings:
            async def get_settings(self):
                return {
                    "timeout": "21", "max_redirects": "7",
                    "rate_limit": "8", "rate_window": "120",
                    "whitelist_users": '["12345678901234567"]',
                }

        dashboard = self.make_dashboard("a-long-test-password", Fernet.generate_key())
        dashboard.store = StoreWithSettings()
        dashboard.access_policy = AccessPolicy(whitelist_users=["12345678901234567"])

        async def scenario():
            response = await dashboard.export_config(make_mocked_request("GET", "/api/config/export"))
            payload = json.loads(response.text)
            self.assertEqual(payload["format"], "bot-bypass-config")
            self.assertEqual(payload["version"], 1)
            self.assertEqual(payload["settings"]["timeout"], 21)
            self.assertEqual(payload["settings"]["whitelist_users"], ["12345678901234567"])
            self.assertNotIn("discord_bot_token", payload["settings"])
            self.assertNotIn("dashboard_password", payload["settings"])
            self.assertNotIn("token_encryption_key", payload["settings"])
            self.assertEqual(set(payload["excluded"]), {
                "discord_bot_token", "dashboard_password", "token_encryption_key",
            })
            self.assertEqual(response.headers["Content-Disposition"], 'attachment; filename="bot-bypass-config.json"')

        asyncio.run(scenario())

    def test_configuration_export_falls_back_when_persisted_numeric_settings_are_invalid(self):
        import json
        from aiohttp.test_utils import make_mocked_request

        class StoreWithSettings:
            async def get_settings(self):
                return {
                    "timeout": "not-a-number",
                    "max_redirects": "999",
                    "rate_limit": "5",
                    "rate_window": "60",
                }

        dashboard = self.make_dashboard("a-long-test-password", Fernet.generate_key())
        dashboard.store = StoreWithSettings()
        from resolver import LinkResolver
        from rate_limit import SlidingWindowRateLimiter
        dashboard.resolver = LinkResolver(timeout=17, max_redirects=8)
        dashboard.rate_limiter = SlidingWindowRateLimiter(9, 90)

        async def scenario():
            response = await dashboard.export_config(
                make_mocked_request("GET", "/api/config/export")
            )
            payload = json.loads(response.text)
            self.assertEqual(payload["settings"]["timeout"], dashboard.resolver.timeout)
            self.assertEqual(
                payload["settings"]["max_redirects"], dashboard.resolver.max_redirects
            )
            self.assertEqual(payload["settings"]["rate_limit"], dashboard.rate_limiter.limit)
            self.assertEqual(
                payload["settings"]["rate_window"],
                dashboard.rate_limiter.window_seconds,
            )

        asyncio.run(scenario())

    def test_configuration_import_validates_and_applies_settings(self):
        from unittest.mock import AsyncMock
        from rate_limit import SlidingWindowRateLimiter
        from access_control import AccessPolicy

        class StoreWithSettings:
            def __init__(self):
                self.values = None
                self.audit = []
            async def set_settings(self, values):
                self.values = values
            async def add_audit_event(self, *args):
                self.audit.append(args)

        dashboard = self.make_dashboard("a-long-test-password", Fernet.generate_key())
        dashboard.store = StoreWithSettings()
        dashboard.resolver = type("Resolver", (), {"timeout": 12, "max_redirects": 10})()
        dashboard.rate_limiter = SlidingWindowRateLimiter(5, 60)
        dashboard.access_policy = AccessPolicy()

        async def scenario():
            backup = {
                "format": "bot-bypass-config", "version": 1,
                "settings": {
                    "timeout": 24, "max_redirects": 9,
                    "rate_limit": 11, "rate_window": 180,
                    "whitelist_users": ["12345678901234567"],
                },
            }
            request = type("Request", (), {
                "json": AsyncMock(return_value=backup),
                "get": lambda self, key, default=None: "operator" if key == "dashboard_actor" else default,
            })()
            response = await dashboard.import_config(request)
            self.assertEqual(response.status, 200)
            self.assertEqual(dashboard.resolver.timeout, 24)
            self.assertEqual(dashboard.resolver.max_redirects, 9)
            self.assertEqual(dashboard.rate_limiter.limit, 11)
            self.assertEqual(dashboard.rate_limiter.window_seconds, 180)
            self.assertEqual(dashboard.access_policy.decision("12345678901234567"), "ALLOW_USER")
            self.assertEqual(len(dashboard.store.audit), 2)
            self.assertEqual(dashboard.store.audit[-1][1], "CONFIGURATION_IMPORTED")

        asyncio.run(scenario())

    def test_configuration_import_rejects_unknown_or_unsupported_backup(self):
        from unittest.mock import AsyncMock
        from aiohttp import web

        dashboard = self.make_dashboard("a-long-test-password", Fernet.generate_key())

        async def scenario():
            bad_version = type("Request", (), {
                "json": AsyncMock(return_value={"format": "bot-bypass-config", "version": 99, "settings": {}}),
                "get": lambda self, key, default=None: default,
            })()
            with self.assertRaises(web.HTTPBadRequest):
                await dashboard.import_config(bad_version)
            bad_key = type("Request", (), {
                "json": AsyncMock(return_value={"format": "bot-bypass-config", "version": 1, "settings": {"discord_bot_token": "secret"}}),
                "get": lambda self, key, default=None: default,
            })()
            with self.assertRaises(web.HTTPBadRequest):
                await dashboard.import_config(bad_key)

            invalid_version_type = type("Request", (), {
                "json": AsyncMock(return_value={"format": "bot-bypass-config", "version": True, "settings": {}}),
                "get": lambda self, key, default=None: default,
            })()
            with self.assertRaises(web.HTTPBadRequest):
                await dashboard.import_config(invalid_version_type)
            for invalid_settings in (
                {"max_redirects": True},
                {"max_redirects": 3.5},
                {"rate_limit": False},
                {"timeout": float("nan")},
                {"timeout": float("inf")},
            ):
                invalid_numeric = type("Request", (), {
                    "json": AsyncMock(return_value={"format": "bot-bypass-config", "version": 1, "settings": invalid_settings}),
                    "get": lambda self, key, default=None: default,
                })()
                with self.assertRaises(web.HTTPBadRequest):
                    await dashboard.import_config(invalid_numeric)

        asyncio.run(scenario())

    def test_dashboard_runner_is_cleaned_up_when_bind_fails(self):
        from unittest.mock import patch

        dashboard = self.make_dashboard("a-long-test-password", Fernet.generate_key())

        class FakeRunner:
            def __init__(self):
                self.cleaned = False
            async def setup(self):
                return None
            async def cleanup(self):
                self.cleaned = True

        class FakeSite:
            async def start(self):
                raise OSError("port already in use")

        runner = FakeRunner()

        async def scenario():
            with patch("dashboard.web.AppRunner", return_value=runner):
                with patch("dashboard.web.TCPSite", return_value=FakeSite()):
                    with self.assertRaisesRegex(OSError, "port already in use"):
                        await dashboard.run()
            self.assertTrue(runner.cleaned)

        asyncio.run(scenario())

    def test_dashboard_exposes_configuration_backup_controls(self):
        from dashboard import PAGE
        self.assertIn('id="configfile"', PAGE)
        self.assertIn("function exportConfig()", PAGE)
        self.assertIn("function importConfig(input)", PAGE)
        self.assertIn("/api/config/export", PAGE)
        self.assertIn("/api/config/import", PAGE)

if __name__ == "__main__":
    unittest.main()
