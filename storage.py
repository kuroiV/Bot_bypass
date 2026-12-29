"""SQLite persistence for resolver history and usage counters."""
from __future__ import annotations

import asyncio
from contextlib import closing
import os
import sqlite3
from pathlib import Path


class Store:
    def __init__(self, database_path: str):
        self.path = Path(database_path)
        self._lock = asyncio.Lock()

    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if os.name == "posix":
            # Create new databases privately before SQLite opens the path.
            fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
            os.close(fd)
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA journal_mode=WAL")
            if os.name == "posix":
                # Resolution URLs and Discord identifiers are private user data.
                os.chmod(self.path, 0o600)
                for suffix in ("-wal", "-shm"):
                    sidecar = Path(str(self.path) + suffix)
                    if sidecar.exists():
                        os.chmod(sidecar, 0o600)
            return db
        except Exception:
            db.close()
            raise

    async def initialize(self):
        async with self._lock:
            await asyncio.to_thread(self._initialize_sync)

    def _initialize_sync(self):
        with closing(self._connect()) as db, db:
            integrity = db.execute("PRAGMA quick_check").fetchone()
            if integrity is None or integrity[0] != "ok":
                detail = integrity[0] if integrity else "no result"
                raise sqlite3.DatabaseError(
                    f"SQLite integrity check failed: {str(detail)[:240]}"
                )
            db.execute("""
                CREATE TABLE IF NOT EXISTS resolutions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    guild_id TEXT,
                    original_url TEXT NOT NULL,
                    destination_url TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    status TEXT NOT NULL,
                    redirect_count INTEGER NOT NULL,
                    duration_ms INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)
            columns = {row["name"] for row in db.execute("PRAGMA table_info(resolutions)")}
            if "duration_ms" not in columns:
                db.execute("ALTER TABLE resolutions ADD COLUMN duration_ms INTEGER NOT NULL DEFAULT 0")
            db.execute("""
                CREATE INDEX IF NOT EXISTS idx_resolutions_user
                ON resolutions(user_id, id DESC)
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS counters (
                    name TEXT PRIMARY KEY,
                    value INTEGER NOT NULL DEFAULT 0
                )
            """)
            db.execute("""
                INSERT OR IGNORE INTO counters(name, value)
                VALUES ('total_resolutions', 0)
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS app_settings (
                    name TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    actor TEXT NOT NULL,
                    action TEXT NOT NULL,
                    target TEXT NOT NULL,
                    details TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS idx_audit_events_id ON audit_events(id DESC)")

    async def backup(self, destination_path: str):
        """Create a consistent SQLite backup, including committed WAL data."""
        destination = Path(destination_path)
        if destination.resolve() == self.path.resolve():
            raise ValueError("Backup destination must differ from the live database.")
        async with self._lock:
            await asyncio.to_thread(self._backup_sync, destination)

    def _backup_sync(self, destination: Path):
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_name(destination.name + ".tmp")
        source_db = target_db = None
        try:
            temporary.unlink(missing_ok=True)
            source_db = self._connect()
            target_db = sqlite3.connect(temporary, timeout=10)
            source_db.backup(target_db)
            check = target_db.execute("PRAGMA quick_check").fetchone()
            if check is None or check[0] != "ok":
                raise sqlite3.DatabaseError("SQLite backup integrity check failed.")
            target_db.close()
            target_db = None
            os.chmod(temporary, 0o600)
            source_db.close()
            source_db = None
            os.replace(temporary, destination)
        finally:
            if target_db is not None:
                target_db.close()
            if source_db is not None:
                source_db.close()
            temporary.unlink(missing_ok=True)

    async def add_resolution(self, user_id, guild_id, original_url,
                             destination_url, provider, status, redirect_count,
                             duration_ms=0):
        values = (
            str(user_id), str(guild_id) if guild_id is not None else None,
            original_url, destination_url, provider, status, redirect_count,
            max(0, int(duration_ms)),
        )
        async with self._lock:
            await asyncio.to_thread(self._add_sync, values)

    def _add_sync(self, values):
        with closing(self._connect()) as db, db:
            db.execute("""
                INSERT INTO resolutions(
                    user_id, guild_id, original_url, destination_url,
                    provider, status, redirect_count, duration_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, values)
            db.execute("""
                UPDATE counters SET value = value + 1
                WHERE name = 'total_resolutions'
            """)

    async def history(self, user_id, limit=8):
        limit = max(1, min(int(limit), 20))
        async with self._lock:
            return await asyncio.to_thread(self._history_sync, str(user_id), limit)

    def _history_sync(self, user_id, limit):
        with closing(self._connect()) as db, db:
            rows = db.execute("""
                SELECT original_url, destination_url, provider, status,
                       redirect_count, duration_ms, created_at
                FROM resolutions WHERE user_id = ?
                ORDER BY id DESC LIMIT ?
            """, (user_id, limit)).fetchall()
            return [dict(row) for row in rows]

    async def stats(self, guild_id=None):
        """Return aggregate statistics, optionally scoped to one Discord guild."""
        async with self._lock:
            return await asyncio.to_thread(self._stats_sync, guild_id)

    def _stats_sync(self, guild_id=None):
        with closing(self._connect()) as db, db:
            scoped = guild_id is not None
            where = " WHERE guild_id = ?" if scoped else ""
            params = (str(guild_id),) if scoped else ()
            total = db.execute(
                "SELECT COUNT(*) AS amount FROM resolutions" + where, params
            ).fetchone()
            providers = db.execute("""
                SELECT provider, COUNT(*) AS amount,
                       SUM(CASE WHEN status = 'RESOLVED' THEN 1 ELSE 0 END) AS successful,
                       SUM(CASE WHEN status = 'RESOLVED' THEN 0 ELSE 1 END) AS failed,
                       ROUND(AVG(duration_ms)) AS avg_duration_ms
                FROM resolutions
            """ + where + " GROUP BY provider ORDER BY amount DESC LIMIT 10", params).fetchall()
            health_where = " WHERE r.created_at >= datetime('now', '-24 hours')"
            health_params = ()
            latest_scope = ""
            if scoped:
                health_where += " AND r.guild_id = ?"
                health_params = (str(guild_id), str(guild_id))
                latest_scope = " AND latest.guild_id = ?"
            provider_health = db.execute("""
                SELECT r.provider,
                       COUNT(*) AS attempts_24h,
                       SUM(CASE WHEN r.status = 'RESOLVED' THEN 1 ELSE 0 END) AS successful_24h,
                       SUM(CASE WHEN r.status = 'RESOLVED' THEN 0 ELSE 1 END) AS failed_24h,
                       ROUND(100.0 * SUM(CASE WHEN r.status = 'RESOLVED' THEN 1 ELSE 0 END) / COUNT(*), 1) AS success_rate_24h,
                       MAX(r.created_at) AS last_attempt,
                       (SELECT latest.status FROM resolutions AS latest
                        WHERE latest.provider = r.provider""" + latest_scope + """
                        ORDER BY latest.id DESC LIMIT 1) AS last_status
                FROM resolutions AS r
            """ + health_where + """
                GROUP BY r.provider
                ORDER BY attempts_24h DESC, r.provider ASC
            """, health_params).fetchall()
            health_rows = []
            for row in provider_health:
                item = dict(row)
                attempts = int(item["attempts_24h"] or 0)
                rate = float(item["success_rate_24h"] or 0)
                item["health"] = (
                    "INSUFFICIENT_DATA" if attempts < 3 else
                    "HEALTHY" if rate >= 80 else
                    "DEGRADED" if rate >= 50 else "UNHEALTHY"
                )
                health_rows.append(item)
            performance = db.execute("""
                SELECT COALESCE(ROUND(AVG(duration_ms)), 0) AS avg_duration_ms,
                       COALESCE(ROUND(AVG(redirect_count), 2), 0) AS avg_redirects,
                       COALESCE(SUM(CASE WHEN status = 'RESOLVED' THEN 1 ELSE 0 END), 0) AS successful,
                       COALESCE(SUM(CASE WHEN status = 'RESOLVED' THEN 0 ELSE 1 END), 0) AS failed
                FROM resolutions
            """ + where, params).fetchone()
            daily = db.execute("""
                SELECT date(created_at) AS day, COUNT(*) AS amount
                FROM resolutions
            """ + where + (" AND " if scoped else " WHERE ") + """
                date(created_at) >= date('now', '-6 days')
                GROUP BY day ORDER BY day
            """, params).fetchall()
            return {
                "total": int(total["amount"] or 0),
                "providers": [dict(row) for row in providers],
                "provider_health": health_rows,
                "performance": dict(performance),
                "daily": [dict(row) for row in daily],
            }

    async def recent_history(self, limit=100):
        limit = max(1, min(int(limit), 500))
        async with self._lock:
            return await asyncio.to_thread(self._recent_history_sync, limit)

    def _recent_history_sync(self, limit):
        with closing(self._connect()) as db, db:
            rows = db.execute("""
                SELECT original_url, destination_url, provider, status,
                       redirect_count, duration_ms, created_at
                FROM resolutions ORDER BY id DESC LIMIT ?
            """, (limit,)).fetchall()
            return [dict(row) for row in rows]

    async def clear_history(self):
        async with self._lock:
            await asyncio.to_thread(self._clear_history_sync)

    def _clear_history_sync(self):
        with closing(self._connect()) as db, db:
            db.execute("DELETE FROM resolutions")
            db.execute("UPDATE counters SET value = 0 WHERE name = 'total_resolutions'")


    async def get_settings(self):
        async with self._lock:
            return await asyncio.to_thread(self._get_settings_sync)

    def _get_settings_sync(self):
        with closing(self._connect()) as db, db:
            rows = db.execute("SELECT name, value FROM app_settings").fetchall()
            return {row["name"]: row["value"] for row in rows}

    async def set_settings(self, values):
        clean = {str(k): str(v) for k, v in values.items()}
        async with self._lock:
            await asyncio.to_thread(self._set_settings_sync, clean)

    def _set_settings_sync(self, values):
        with closing(self._connect()) as db, db:
            db.executemany(
                "INSERT INTO app_settings(name, value) VALUES (?, ?) "
                "ON CONFLICT(name) DO UPDATE SET value=excluded.value",
                list(values.items()),
            )


    async def add_audit_event(self, actor, action, target="dashboard", details=""):
        values = (str(actor)[:64], str(action)[:80], str(target)[:120], str(details)[:500])
        async with self._lock:
            await asyncio.to_thread(self._add_audit_event_sync, values)

    def _add_audit_event_sync(self, values):
        with closing(self._connect()) as db, db:
            db.execute(
                "INSERT INTO audit_events(actor, action, target, details) VALUES (?, ?, ?, ?)",
                values,
            )
            db.execute("""
                DELETE FROM audit_events
                WHERE id NOT IN (SELECT id FROM audit_events ORDER BY id DESC LIMIT 1000)
            """)

    async def recent_audit_events(self, limit=100):
        limit = max(1, min(int(limit), 200))
        async with self._lock:
            return await asyncio.to_thread(self._recent_audit_events_sync, limit)

    def _recent_audit_events_sync(self, limit):
        with closing(self._connect()) as db, db:
            rows = db.execute("""
                SELECT actor, action, target, details, created_at
                FROM audit_events ORDER BY id DESC LIMIT ?
            """, (limit,)).fetchall()
            return [dict(row) for row in rows]
