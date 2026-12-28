import asyncio
import tempfile
import unittest
from pathlib import Path

from storage import Store


class StoreDashboardTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
