"""
Edge SQLite Buffer
------------------
Two responsibilities in a single SQLite file:

1. readings_buffer   — offline queue that stores sensor readings when MQTT
                        is unavailable.  Flushed chronologically on reconnect.

2. edge_config_cache — stores the last config payload received from the cloud
                        so the edge can start in offline mode without any
                        cloud connection.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, AsyncIterator

import aiosqlite

# ── Schema ────────────────────────────────────────────────────────────────────

_SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA synchronous  = NORMAL;

CREATE TABLE IF NOT EXISTS readings_buffer (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    ts            INTEGER NOT NULL,          -- Unix epoch ms
    site_id       TEXT    NOT NULL,
    device_id     TEXT    NOT NULL,
    parameter_id  TEXT    NOT NULL,
    value         REAL    NOT NULL,
    raw_value     REAL,
    unit          TEXT,
    payload_json  TEXT    NOT NULL           -- full JSON string for MQTT publish
);

CREATE INDEX IF NOT EXISTS idx_rb_ts ON readings_buffer(ts);

CREATE TABLE IF NOT EXISTS edge_config_cache (
    key           TEXT    PRIMARY KEY,       -- always 'config'
    config_json   TEXT    NOT NULL,
    config_version INTEGER NOT NULL DEFAULT 0,
    saved_at      INTEGER NOT NULL           -- Unix epoch seconds
);
"""


class SQLiteBuffer:
    """
    Async context manager wrapping an aiosqlite connection.

    Usage:
        async with SQLiteBuffer(db_path) as buf:
            await buf.push(readings)
            async for batch in buf.flush_batches(100):
                ...  # publish batch, then call buf.ack(batch_ids)
    """

    def __init__(self, db_path: str | Path, max_rows: int = 86_400) -> None:
        self._db_path = Path(db_path)
        self._max_rows = max_rows
        self._db: aiosqlite.Connection | None = None

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    async def open(self) -> None:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._db = await aiosqlite.connect(str(self._db_path))
        self._db.row_factory = aiosqlite.Row
        await self._db.executescript(_SCHEMA_SQL)
        await self._db.commit()

    async def close(self) -> None:
        if self._db:
            await self._db.close()
            self._db = None

    async def __aenter__(self) -> "SQLiteBuffer":
        await self.open()
        return self

    async def __aexit__(self, *_: Any) -> None:
        await self.close()

    # ── Readings buffer ───────────────────────────────────────────────────────

    async def push(self, readings: list[dict]) -> None:
        """
        Append a list of reading dicts to the buffer.
        Each dict must have: ts, site_id, device_id, parameter_id,
                             value, raw_value, unit, payload_json
        Oldest rows are trimmed when buffer exceeds max_rows.
        """
        assert self._db is not None
        rows = [
            (
                r["ts"],
                r["site_id"],
                r["device_id"],
                r["parameter_id"],
                r["value"],
                r.get("raw_value"),
                r.get("unit"),
                r["payload_json"],
            )
            for r in readings
        ]
        await self._db.executemany(
            """
            INSERT INTO readings_buffer
                (ts, site_id, device_id, parameter_id, value, raw_value, unit, payload_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )

        # Trim oldest rows if over limit
        await self._db.execute(
            """
            DELETE FROM readings_buffer
            WHERE id IN (
                SELECT id FROM readings_buffer
                ORDER BY ts ASC
                LIMIT MAX(0, (SELECT COUNT(*) FROM readings_buffer) - ?)
            )
            """,
            (self._max_rows,),
        )

        await self._db.commit()

    async def count(self) -> int:
        """Return number of buffered (unacked) rows."""
        assert self._db is not None
        async with self._db.execute(
            "SELECT COUNT(*) FROM readings_buffer"
        ) as cur:
            row = await cur.fetchone()
            return row[0] if row else 0

    async def flush_batches(
        self, batch_size: int = 100
    ) -> AsyncIterator[list[dict]]:
        """
        Async generator that yields batches of rows ordered by ts ASC.
        Caller must call ack(ids) after each batch is successfully published.
        """
        assert self._db is not None
        while True:
            async with self._db.execute(
                """
                SELECT id, ts, site_id, device_id, parameter_id,
                       value, raw_value, unit, payload_json
                FROM readings_buffer
                ORDER BY ts ASC
                LIMIT ?
                """,
                (batch_size,),
            ) as cur:
                rows = await cur.fetchall()

            if not rows:
                break

            yield [dict(r) for r in rows]

    async def ack(self, ids: list[int]) -> None:
        """Delete successfully published rows by primary key."""
        assert self._db is not None
        placeholders = ",".join("?" * len(ids))
        await self._db.execute(
            f"DELETE FROM readings_buffer WHERE id IN ({placeholders})",
            ids,
        )
        await self._db.commit()

    # ── Config cache ──────────────────────────────────────────────────────────

    async def save_config(self, config: dict, version: int) -> None:
        """Upsert the latest cloud config payload."""
        assert self._db is not None
        await self._db.execute(
            """
            INSERT INTO edge_config_cache (key, config_json, config_version, saved_at)
            VALUES ('config', ?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                config_json    = excluded.config_json,
                config_version = excluded.config_version,
                saved_at       = excluded.saved_at
            """,
            (json.dumps(config), version, int(time.time())),
        )
        await self._db.commit()

    async def load_config(self) -> tuple[dict | None, int]:
        """
        Load the cached config payload.
        Returns (config_dict, config_version) or (None, 0) if not cached.
        """
        assert self._db is not None
        async with self._db.execute(
            "SELECT config_json, config_version FROM edge_config_cache WHERE key = 'config'"
        ) as cur:
            row = await cur.fetchone()

        if row is None:
            return None, 0

        return json.loads(row["config_json"]), row["config_version"]

    async def clear_config(self) -> None:
        """Remove the cached config (force re-sync from cloud on next connect)."""
        assert self._db is not None
        await self._db.execute(
            "DELETE FROM edge_config_cache WHERE key = 'config'"
        )
        await self._db.commit()
