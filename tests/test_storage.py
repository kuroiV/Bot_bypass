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
                )
                rows = await store.recent_history(limit=10)
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["provider"], "Example")
                self.assertEqual(rows[0]["status"], "RESOLVED")
                self.assertEqual((await store.stats())["total"], 1)
                self.assertEqual(sum(day["amount"] for day in (await store.stats())["daily"]), 1)

                await store.clear_history()
                self.assertEqual(await store.recent_history(limit=10), [])
                self.assertEqual((await store.stats())["total"], 0)

            asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()
