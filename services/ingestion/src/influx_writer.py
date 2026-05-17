"""
InfluxDB Writer
---------------
Receives parsed reading dicts and writes them to InfluxDB using the
line protocol.  Readings are buffered internally and flushed either when
the batch is full or on a time interval — whichever comes first.

InfluxDB measurement schema:
    measurement : sensor_readings
    tags        : edge_id, site_id, device_id, parameter_id, unit
    fields      : value (float), raw_value (float)
    timestamp   : ts_ms converted to nanoseconds (InfluxDB default precision)

Idempotency:
    InfluxDB treats a point with the same (measurement + tags + timestamp) as
    an upsert.  Replaying the same batch twice is safe — the second write
    simply overwrites the same point with identical data.
"""

from __future__ import annotations

import asyncio
import time
from typing import Optional

import structlog
from influxdb_client import InfluxDBClient, Point, WriteOptions
from influxdb_client.client.exceptions import InfluxDBError
from influxdb_client.client.write_api import WriteType

from .settings import Settings

log = structlog.get_logger(__name__)


class InfluxWriter:
    """
    Thread-safe async InfluxDB writer with internal batching.

    Usage:
        async with InfluxWriter(settings) as writer:
            await writer.write(readings)
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: Optional[InfluxDBClient] = None
        self._write_api = None
        self._queue: asyncio.Queue[list[dict]] = asyncio.Queue(maxsize=0)
        self._flush_task: Optional[asyncio.Task] = None
        self._running = False

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    async def start(self) -> None:
        s = self._settings
        self._client = InfluxDBClient(
            url   = s.influxdb_url,
            token = s.influxdb_token,
            org   = s.influxdb_org,
        )
        self._write_api = self._client.write_api(
            write_options=WriteOptions(
                write_type        = WriteType.batching,
                batch_size        = s.influx_batch_size,
                flush_interval    = int(s.influx_flush_interval * 1000),  # ms
                max_retries       = 3,
                max_retry_delay   = 30_000,
                exponential_base  = 2,
            )
        )
        self._running = True
        log.info(
            "influx.connected",
            url    = s.influxdb_url,
            bucket = s.influxdb_bucket,
        )

    async def stop(self) -> None:
        self._running = False
        if self._write_api:
            self._write_api.close()
        if self._client:
            self._client.close()
        log.info("influx.stopped")

    async def __aenter__(self) -> "InfluxWriter":
        await self.start()
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.stop()

    # ── Writing ───────────────────────────────────────────────────────────────

    async def write(self, readings: list[dict]) -> int:
        """
        Write a list of reading dicts to InfluxDB.

        Each dict must have:
            edge_id, site_id, device_id, parameter_id,
            value, raw_value (optional), unit, ts_ms

        Returns the number of points successfully submitted.
        Raises InfluxDBError on write failure.
        """
        if not readings or self._write_api is None:
            return 0

        s = self._settings
        points = []

        for r in readings:
            value = r.get("value")
            if value is None:
                continue

            try:
                p = (
                    Point("sensor_readings")
                    .tag("edge_id",      r.get("edge_id", "unknown"))
                    .tag("site_id",      r.get("site_id", "unknown"))
                    .tag("device_id",    r["device_id"])
                    .tag("parameter_id", r["parameter_id"])
                    .tag("unit",         r.get("unit", ""))
                    .field("value",      float(value))
                    .field("raw_value",  float(r.get("raw_value") or value))
                    .time(int(r["ts_ms"]) * 1_000_000)  # ms → ns
                )
                points.append(p)
            except (KeyError, TypeError, ValueError) as exc:
                log.warning(
                    "influx.point_build_error",
                    device_id   = r.get("device_id"),
                    parameter_id= r.get("parameter_id"),
                    error       = str(exc),
                )

        if not points:
            return 0

        # write_api.write is synchronous (the SDK handles async internally)
        # Run in thread pool to avoid blocking the event loop
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(
            None,
            lambda: self._write_api.write(
                bucket = s.influxdb_bucket,
                org    = s.influxdb_org,
                record = points,
            ),
        )

        log.debug("influx.written", count=len(points))
        return len(points)
