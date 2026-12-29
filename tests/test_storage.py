import asyncio
import tempfile
import unittest
from pathlib import Path

from storage import Store


class StoreDashboardTests(unittest.TestCase):
    def test_initialize_migrates_legacy_database(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.sqlite3"
            import sqlite3
            with sqlite3.connect(path) as db:
                db.execute("""
                    CREATE TABLE resolutions (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id TEXT NOT NULL,
                        guild_id TEXT,
                        original_url TEXT NOT NULL,
                        destination_url TEXT NOT NULL,
                        provider TEXT NOT NULL,
                        status TEXT NOT NULL,
                        redirect_count INTEGER NOT NULL,
                        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                db.execute("""
                    INSERT INTO resolutions(user_id, original_url, destination_url,
                        provider, status, redirect_count)
                    VALUES ('1', 'https://a.test', 'https://b.test', 'Legacy',
                        'RESOLVED', 1)
                """)
            db.close()
            store = Store(str(path))

            async def scenario():
                await store.initialize()
                rows = await store.recent_history()
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["duration_ms"], 0)
                stats = await store.stats()
                self.assertEqual(stats["providers"][0]["avg_duration_ms"], 0)

            asyncio.run(scenario())

    def test_initialize_fails_fast_on_corrupt_database(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "corrupt.sqlite3"
            path.write_bytes(b"not a sqlite database")
            store = Store(str(path))

            async def scenario():
                import sqlite3
                with self.assertRaises(sqlite3.DatabaseError):
                    await store.initialize()

            asyncio.run(scenario())

    def test_database_file_is_private_on_posix(self):
        import os
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "private.sqlite3"
            store = Store(str(path))
            asyncio.run(store.initialize())
            if os.name == "posix":
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_wal_sidecars_are_private_on_posix(self):
        import os
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "wal-private.sqlite3"
            store = Store(str(path))
            db = store._connect()
            try:
                db.execute("CREATE TABLE private_data (value TEXT)")
                if os.name == "posix":
                    for suffix in ("-wal", "-shm"):
                        sidecar = Path(str(path) + suffix)
                        if sidecar.exists():
                            self.assertEqual(sidecar.stat().st_mode & 0o777, 0o600)
            finally:
                db.close()

    def test_initialize_passes_sqlite_integrity_check_for_valid_database(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(str(Path(directory) / "valid.sqlite3"))

            async def scenario():
                await store.initialize()
                await store.add_resolution(
                    user_id=1, guild_id=None,
                    original_url="https://short.example/a",
                    destination_url="https://example.com/",
                    provider="Example", status="RESOLVED",
                    redirect_count=1, duration_ms=20,
                )
                await store.initialize()
                self.assertEqual(len(await store.recent_history()), 1)

            asyncio.run(scenario())

    def test_online_backup_contains_committed_data_and_is_valid(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = Store(str(root / "live.sqlite3"))
            backup_path = root / "backups" / "snapshot.sqlite3"

            async def scenario():
                await source.initialize()
                await source.add_resolution(
                    user_id=42, guild_id=None,
                    original_url="https://short.example/x",
                    destination_url="https://example.com/final",
                    provider="BackupTest", status="RESOLVED",
                    redirect_count=2, duration_ms=35,
                )
                await source.backup(str(backup_path))
                restored = Store(str(backup_path))
                await restored.initialize()
                rows = await restored.recent_history()
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["provider"], "BackupTest")
                self.assertEqual(rows[0]["destination_url"], "https://example.com/final")
                self.assertEqual((await restored.stats())["total"], 1)

            asyncio.run(scenario())
            self.assertTrue(backup_path.is_file())
            self.assertFalse((backup_path.with_name(backup_path.name + ".tmp")).exists())

    def test_online_backup_replaces_old_snapshot_with_private_file(self):
        import os
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = Store(str(root / "live.sqlite3"))
            backup_path = root / "snapshot.sqlite3"

            async def scenario():
                await store.initialize()
                await store.add_resolution(
                    user_id=1, guild_id=None,
                    original_url="https://short.example/one",
                    destination_url="https://example.com/one",
                    provider="BackupTest", status="RESOLVED",
                    redirect_count=1, duration_ms=10,
                )
                await store.backup(str(backup_path))
                await store.add_resolution(
                    user_id=2, guild_id=None,
                    original_url="https://short.example/two",
                    destination_url="https://example.com/two",
                    provider="BackupTest", status="RESOLVED",
                    redirect_count=1, duration_ms=20,
                )
                await store.backup(str(backup_path))
                snapshot = Store(str(backup_path))
                await snapshot.initialize()
                self.assertEqual(len(await snapshot.recent_history()), 2)

            asyncio.run(scenario())
            if os.name == "posix":
                self.assertEqual(backup_path.stat().st_mode & 0o777, 0o600)

    def test_online_backup_rejects_live_database_as_destination(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "live.sqlite3")
            store = Store(path)

            async def scenario():
                await store.initialize()
                with self.assertRaises(ValueError):
                    await store.backup(path)

            asyncio.run(scenario())

    def test_runtime_settings_persist_across_store_instances(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "settings.sqlite3")
            first = Store(path)
            second = Store(path)

            async def scenario():
                await first.initialize()
                await first.set_settings({
                    "rate_limit": 12, "rate_window": 90,
                    "timeout": 18, "max_redirects": 8,
                })
                await second.initialize()
                saved = await second.get_settings()
                self.assertEqual(saved["rate_limit"], "12")
                self.assertEqual(saved["rate_window"], "90")
                self.assertEqual(saved["timeout"], "18")
                self.assertEqual(saved["max_redirects"], "8")

            asyncio.run(scenario())

    def test_concurrent_writes_preserve_every_resolution(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(str(Path(directory) / "concurrent.sqlite3"))

            async def scenario():
                await store.initialize()
                await asyncio.gather(*(
                    store.add_resolution(
                        user_id=index,
                        guild_id=777,
                        original_url=f"https://short.example/{index}",
                        destination_url=f"https://example.com/{index}",
                        provider="ConcurrentTest",
                        status="RESOLVED",
                        redirect_count=1,
                        duration_ms=index,
                    )
                    for index in range(40)
                ))
                self.assertEqual((await store.stats(guild_id=777))["total"], 40)
                self.assertEqual(len(await store.recent_history(limit=100)), 40)

            asyncio.run(scenario())

    def test_recent_history_and_clear(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(str(Path(directory) / "test.sqlite3"))

            async def scenario():
                await store.initialize()
                await store.add_resolution(
                    user_id=123,
                    guild_id=456,
                    original_url="https://short.example/a",
                    destination_url="https://example.com/final",
                    provider="Example",
                    status="RESOLVED",
                    redirect_count=1,
                    duration_ms=120,
                )
                rows = await store.recent_history(limit=10)
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["provider"], "Example")
                self.assertEqual(rows[0]["status"], "RESOLVED")
                await store.add_resolution(
                    user_id=789,
                    guild_id=456,
                    original_url="https://short.example/b",
                    destination_url="https://short.example/b",
                    provider="Example",
                    status="HTTP_503",
                    redirect_count=0,
                    duration_ms=280,
                )
                stats = await store.stats()
                self.assertEqual(stats["total"], 2)
                self.assertEqual(sum(day["amount"] for day in stats["daily"]), 2)
                provider = next(row for row in stats["providers"] if row["provider"] == "Example")
                self.assertEqual(provider["amount"], 2)
                self.assertEqual(provider["successful"], 1)
                self.assertEqual(provider["failed"], 1)
                self.assertEqual(provider["avg_duration_ms"], 200)
                performance = stats["performance"]
                self.assertEqual(performance["avg_duration_ms"], 200)
                self.assertEqual(performance["successful"], 1)
                self.assertEqual(performance["failed"], 1)
                self.assertEqual(rows[0]["duration_ms"], 120)

                await store.clear_history()
                self.assertEqual(await store.recent_history(limit=10), [])
                self.assertEqual((await store.stats())["total"], 0)

            asyncio.run(scenario())



    def test_stats_are_scoped_to_requested_guild(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(str(Path(directory) / "guild-stats.sqlite3"))

            async def scenario():
                await store.initialize()
                for guild_id, provider, status in (
                    (111, "GuildOne", "RESOLVED"),
                    (111, "GuildOne", "HTTP_503"),
                    (222, "GuildTwo", "RESOLVED"),
                    (None, "DirectMessage", "RESOLVED"),
                ):
                    await store.add_resolution(
                        user_id=1, guild_id=guild_id,
                        original_url="https://short.example/a",
                        destination_url="https://example.com/final",
                        provider=provider, status=status,
                        redirect_count=1, duration_ms=100,
                    )
                first = await store.stats(guild_id=111)
                self.assertEqual(first["total"], 2)
                self.assertEqual([row["provider"] for row in first["providers"]], ["GuildOne"])
                self.assertEqual(first["performance"]["successful"], 1)
                self.assertEqual(first["performance"]["failed"], 1)
                self.assertEqual(sum(row["amount"] for row in first["daily"]), 2)
                self.assertEqual((await store.stats(guild_id=222))["total"], 1)
                self.assertEqual((await store.stats(guild_id=999))["total"], 0)
                # Existing dashboard callers retain global aggregate statistics.
                self.assertEqual((await store.stats())["total"], 4)

            asyncio.run(scenario())

    def test_audit_events_persist_and_are_bounded(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "audit.sqlite3")
            store = Store(path)

            async def scenario():
                await store.initialize()
                await store.add_audit_event("operator", "SETTINGS_UPDATED", "resolver", "timeout changed")
                await store.add_audit_event("operator", "BOT_DISCONNECTED", "bot", "stopped")
                rows = await store.recent_audit_events(limit=10)
                self.assertEqual(len(rows), 2)
                self.assertEqual(rows[0]["action"], "BOT_DISCONNECTED")
                self.assertEqual(rows[1]["actor"], "operator")
                self.assertEqual(rows[1]["details"], "timeout changed")
                reopened = Store(path)
                await reopened.initialize()
                self.assertEqual(len(await reopened.recent_audit_events()), 2)

            asyncio.run(scenario())

    def test_provider_health_uses_real_last_24_hour_outcomes(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(str(Path(directory) / "health.sqlite3"))

            async def scenario():
                await store.initialize()
                for status in ("RESOLVED", "RESOLVED", "HTTP_503"):
                    await store.add_resolution(
                        user_id=1, guild_id=None,
                        original_url="https://short.example/a",
                        destination_url="https://example.com/final",
                        provider="Example", status=status,
                        redirect_count=1, duration_ms=100,
                    )
                await store.add_resolution(
                    user_id=1, guild_id=None,
                    original_url="https://other.example/a",
                    destination_url="https://example.com/final",
                    provider="NewProvider", status="RESOLVED",
                    redirect_count=1, duration_ms=80,
                )
                stats = await store.stats()
                health = {row["provider"]: row for row in stats["provider_health"]}
                self.assertEqual(health["Example"]["attempts_24h"], 3)
                self.assertEqual(health["Example"]["successful_24h"], 2)
                self.assertEqual(health["Example"]["failed_24h"], 1)
                self.assertEqual(health["Example"]["success_rate_24h"], 66.7)
                self.assertEqual(health["Example"]["health"], "DEGRADED")
                self.assertEqual(health["Example"]["last_status"], "HTTP_503")
                self.assertEqual(health["NewProvider"]["health"], "INSUFFICIENT_DATA")

            asyncio.run(scenario())

if __name__ == "__main__":
    unittest.main()
