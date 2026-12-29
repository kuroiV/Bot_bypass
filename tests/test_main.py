import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import main
from request_admission import RequestAdmission
from resolver import ResolverError


class BypassCommandTests(unittest.IsolatedAsyncioTestCase):
    def make_interaction(self):
        return SimpleNamespace(
            user=SimpleNamespace(id=123456789012345678),
            guild_id=234567890123456789,
            response=SimpleNamespace(
                defer=AsyncMock(), send_message=AsyncMock()
            ),
            followup=SimpleNamespace(send=AsyncMock()),
        )

    async def test_busy_admission_rejects_without_starting_resolution(self):
        admission = RequestAdmission(1)
        self.assertTrue(await admission.try_acquire())
        resolver = SimpleNamespace(resolve=AsyncMock())
        store = SimpleNamespace(add_resolution=AsyncMock())
        monitor = SimpleNamespace(start=Mock(), finish=Mock())
        interaction = self.make_interaction()

        with patch.multiple(
            main,
            resolve_admission=admission,
            resolver=resolver,
            store=store,
            request_monitor=monitor,
            access_policy=SimpleNamespace(decision=Mock(return_value="NORMAL")),
            bypass_limiter=SimpleNamespace(check=Mock(return_value=(True, 0))),
        ):
            await main.bypass.callback(interaction, "https://bit.ly/example")

        interaction.response.defer.assert_awaited_once()
        interaction.followup.send.assert_awaited_once()
        self.assertIn("capacity is full", interaction.followup.send.await_args.args[0])
        resolver.resolve.assert_not_awaited()
        store.add_resolution.assert_not_awaited()
        monitor.start.assert_not_called()
        admission.release()

    async def test_successful_resolution_releases_admission(self):
        result = SimpleNamespace(
            status="RESOLVED",
            original_url="https://bit.ly/example",
            destination_url="https://example.com/final",
            provider="Bitly",
            chain=["https://bit.ly/example", "https://example.com/final"],
            delta_flow=None,
        )
        resolver = SimpleNamespace(resolve=AsyncMock(return_value=result))
        store = SimpleNamespace(add_resolution=AsyncMock())
        monitor = SimpleNamespace(start=Mock(return_value="request-1"), finish=Mock())
        admission = RequestAdmission(1)
        interaction = self.make_interaction()

        with patch.multiple(
            main,
            resolve_admission=admission,
            resolve_slots=asyncio.Semaphore(1),
            resolver=resolver,
            store=store,
            request_monitor=monitor,
            access_policy=SimpleNamespace(decision=Mock(return_value="NORMAL")),
            bypass_limiter=SimpleNamespace(check=Mock(return_value=(True, 0))),
        ):
            await main.bypass.callback(interaction, "https://bit.ly/example")

        resolver.resolve.assert_awaited_once_with("https://bit.ly/example")
        store.add_resolution.assert_awaited_once()
        monitor.start.assert_called_once_with("https://bit.ly/example")
        monitor.finish.assert_called_once_with("request-1")
        interaction.followup.send.assert_awaited_once()
        self.assertTrue(await admission.try_acquire())
        admission.release()

    async def test_run_services_applies_valid_persisted_settings_atomically(self):
        settings = {
            "timeout": "18",
            "max_redirects": "8",
            "rate_limit": "12",
            "rate_window": "90",
            "whitelist_users": json.dumps(["12345678901234567"]),
        }
        store = SimpleNamespace(
            initialize=AsyncMock(),
            get_settings=AsyncMock(return_value=settings),
        )
        resolver = SimpleNamespace(timeout=12.0, max_redirects=10)
        limiter = SimpleNamespace(
            limit=5, window_seconds=60, configure=Mock()
        )
        policy = main.AccessPolicy()
        dashboard_instance = SimpleNamespace(run=AsyncMock())

        with patch.multiple(
            main, store=store, resolver=resolver,
            bypass_limiter=limiter, access_policy=policy,
        ), patch("dashboard.Dashboard", return_value=dashboard_instance):
            await main.run_services()

        self.assertEqual(resolver.timeout, 18.0)
        self.assertEqual(resolver.max_redirects, 8)
        limiter.configure.assert_called_once_with(12, 90)
        self.assertEqual(policy.whitelist_users, {"12345678901234567"})
        dashboard_instance.run.assert_awaited_once()

    async def test_run_services_falls_back_on_invalid_persisted_settings(self):
        settings = {
            "timeout": "nan",
            "max_redirects": "999",
            "rate_limit": "12",
            "rate_window": "90",
        }
        store = SimpleNamespace(
            initialize=AsyncMock(),
            get_settings=AsyncMock(return_value=settings),
        )
        resolver = SimpleNamespace(timeout=99.0, max_redirects=19)
        limiter = SimpleNamespace(
            limit=5, window_seconds=60, configure=Mock()
        )
        policy = main.AccessPolicy(whitelist_users=["12345678901234567"])
        dashboard_instance = SimpleNamespace(run=AsyncMock())

        with patch.multiple(
            main, store=store, resolver=resolver,
            bypass_limiter=limiter, access_policy=policy,
        ), patch("dashboard.Dashboard", return_value=dashboard_instance):
            await main.run_services()

        self.assertEqual(resolver.timeout, main.TIMEOUT)
        self.assertEqual(resolver.max_redirects, main.MAX_REDIRECTS)
        limiter.configure.assert_called_once_with(
            main.BYPASS_RATE_LIMIT, main.BYPASS_RATE_WINDOW
        )
        self.assertEqual(policy.snapshot(), main.AccessPolicy().snapshot())
        dashboard_instance.run.assert_awaited_once()

    async def test_denied_user_is_rejected_before_defer(self):
        interaction = self.make_interaction()
        policy = SimpleNamespace(decision=Mock(return_value="DENY_USER"))
        resolver = SimpleNamespace(resolve=AsyncMock())

        with patch.multiple(
            main,
            access_policy=policy,
            resolver=resolver,
        ):
            await main.bypass.callback(interaction, "https://bit.ly/example")

        interaction.response.send_message.assert_awaited_once()
        self.assertTrue(interaction.response.send_message.await_args.kwargs["ephemeral"])
        interaction.response.defer.assert_not_awaited()
        resolver.resolve.assert_not_awaited()

    async def test_rate_limited_user_is_rejected_and_recorded(self):
        interaction = self.make_interaction()
        limiter = SimpleNamespace(
            check=Mock(return_value=(False, 7)),
            record_block=Mock(),
        )
        policy = SimpleNamespace(decision=Mock(return_value="NORMAL"))

        with patch.multiple(
            main,
            access_policy=policy,
            bypass_limiter=limiter,
        ):
            await main.bypass.callback(interaction, "https://bit.ly/example")

        limiter.check.assert_called_once_with(
            (str(interaction.guild_id), str(interaction.user.id))
        )
        limiter.record_block.assert_called_once_with(
            (str(interaction.guild_id), str(interaction.user.id)), 7
        )
        interaction.response.send_message.assert_awaited_once()
        interaction.response.defer.assert_not_awaited()

    async def test_cancelled_resolution_releases_admission_and_monitor(self):
        resolver = SimpleNamespace(
            resolve=AsyncMock(side_effect=asyncio.CancelledError())
        )
        store = SimpleNamespace(add_resolution=AsyncMock())
        monitor = SimpleNamespace(start=Mock(return_value="request-cancelled"), finish=Mock())
        admission = RequestAdmission(1)
        interaction = self.make_interaction()

        with patch.multiple(
            main,
            resolve_admission=admission,
            resolve_slots=asyncio.Semaphore(1),
            resolver=resolver,
            store=store,
            request_monitor=monitor,
            access_policy=SimpleNamespace(decision=Mock(return_value="NORMAL")),
            bypass_limiter=SimpleNamespace(check=Mock(return_value=(True, 0))),
        ):
            with self.assertRaises(asyncio.CancelledError):
                await main.bypass.callback(interaction, "https://bit.ly/example")

        monitor.finish.assert_called_once_with("request-cancelled")
        store.add_resolution.assert_not_awaited()
        self.assertTrue(await admission.try_acquire())
        admission.release()

    async def test_providers_command_lists_recognized_names_privately(self):
        interaction = self.make_interaction()
        await main.providers.callback(interaction)
        interaction.response.send_message.assert_awaited_once()
        self.assertTrue(interaction.response.send_message.await_args.kwargs["ephemeral"])
        embed = interaction.response.send_message.await_args.kwargs["embed"]
        self.assertIn("Bitly", embed.description)
        self.assertIn("Delta", embed.description)

    async def test_history_is_scoped_to_invoking_user(self):
        interaction = self.make_interaction()
        store = SimpleNamespace(history=AsyncMock(return_value=[]))

        with patch.object(main, "store", store):
            await main.history.callback(interaction)

        store.history.assert_awaited_once_with(interaction.user.id)
        interaction.response.send_message.assert_awaited_once()

    async def test_stats_rejects_direct_messages(self):
        interaction = self.make_interaction()
        interaction.guild = None
        store = SimpleNamespace(stats=AsyncMock())

        with patch.object(main, "store", store):
            await main.stats.callback(interaction)

        store.stats.assert_not_awaited()
        interaction.response.send_message.assert_awaited_once()
        self.assertTrue(interaction.response.send_message.await_args.kwargs["ephemeral"])

    async def test_stats_requires_manage_guild_permission(self):
        interaction = self.make_interaction()
        interaction.guild = object()
        interaction.user.guild_permissions = SimpleNamespace(manage_guild=False)
        store = SimpleNamespace(stats=AsyncMock())

        with patch.object(main, "store", store):
            await main.stats.callback(interaction)

        store.stats.assert_not_awaited()
        interaction.response.send_message.assert_awaited_once()
        self.assertTrue(interaction.response.send_message.await_args.kwargs["ephemeral"])

    async def test_stats_queries_only_the_invoking_guild(self):
        interaction = self.make_interaction()
        interaction.guild = object()
        interaction.user.guild_permissions = SimpleNamespace(manage_guild=True)
        store = SimpleNamespace(stats=AsyncMock(return_value={
            "total": 0, "providers": [],
        }))

        with patch.object(main, "store", store):
            await main.stats.callback(interaction)

        store.stats.assert_awaited_once_with(guild_id=interaction.guild_id)
        interaction.response.send_message.assert_awaited_once()
        self.assertTrue(interaction.response.send_message.await_args.kwargs["ephemeral"])

    async def test_resolver_error_still_releases_admission_and_monitor(self):
        resolver = SimpleNamespace(
            resolve=AsyncMock(side_effect=ResolverError("safe failure"))
        )
        store = SimpleNamespace(add_resolution=AsyncMock())
        monitor = SimpleNamespace(start=Mock(return_value="request-2"), finish=Mock())
        admission = RequestAdmission(1)
        interaction = self.make_interaction()

        with patch.multiple(
            main,
            resolve_admission=admission,
            resolve_slots=asyncio.Semaphore(1),
            resolver=resolver,
            store=store,
            request_monitor=monitor,
            access_policy=SimpleNamespace(decision=Mock(return_value="NORMAL")),
            bypass_limiter=SimpleNamespace(check=Mock(return_value=(True, 0))),
        ):
            await main.bypass.callback(interaction, "https://bit.ly/example")

        store.add_resolution.assert_not_awaited()
        monitor.finish.assert_called_once_with("request-2")
        interaction.followup.send.assert_awaited_once()
        self.assertTrue(await admission.try_acquire())
        admission.release()


if __name__ == "__main__":
    unittest.main()
