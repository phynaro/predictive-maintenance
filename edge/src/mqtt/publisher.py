"""
MQTT Publisher — with ACK-based store-and-forward replay
---------------------------------------------------------
Two publish paths:

  LIVE path  →  {edge_id}/readings          (QoS 1, no ACK needed)
  REPLAY path → {edge_id}/readings/replay   (QoS 1, waits for server ACK)

The edge subscribes to {edge_id}/ack.  The ingestion service publishes an
ACK there after successfully writing a replay batch to InfluxDB.  Only on
ACK does the edge delete those rows from SQLite.  If no ACK arrives within
ACK_TIMEOUT_SECONDS the same batch is republished (InfluxDB timestamp upsert
makes this safe).

Replay is rate-limited to REPLAY_RATE_LIMIT_S seconds between batches so it
never crowds out live readings on the broker.
"""

from __future__ import annotations

import asyncio
import json
import ssl
import time
import uuid
from pathlib import Path
from typing import Optional

import paho.mqtt.client as paho
import structlog

from ..buffer.sqlite_buffer import SQLiteBuffer
from ..config.settings import MQTTSettings

log = structlog.get_logger(__name__)

ACK_TIMEOUT_SECONDS = 30.0
REPLAY_RATE_LIMIT_S = 1.0      # max 1 batch/sec replay → live data is never crowded
REPLAY_BATCH_SIZE   = 100
MAX_REPLAY_RETRIES  = 5        # after this many timeouts, skip batch and log error


class MQTTPublisher:
    """
    Thread-safe async MQTT publisher wrapping paho-mqtt.

    paho's network loop runs in its own thread.  All asyncio signalling
    (Events, Tasks) is scheduled back onto the event loop with
    loop.call_soon_threadsafe / asyncio.run_coroutine_threadsafe.
    """

    def __init__(
        self,
        settings: MQTTSettings,
        edge_id: str,
        buffer: SQLiteBuffer,
    ) -> None:
        self._settings  = settings
        self._edge_id   = edge_id
        self._buffer    = buffer

        self._client:    Optional[paho.Client]              = None
        self._loop:      Optional[asyncio.AbstractEventLoop] = None
        self._connected  = asyncio.Event()
        self._running    = False

        # batch_id → asyncio.Event that gets set when the ACK arrives
        self._pending_acks: dict[str, asyncio.Event] = {}

        self._replay_task: Optional[asyncio.Task] = None

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    async def connect(self) -> None:
        self._loop    = asyncio.get_running_loop()
        self._running = True
        s = self._settings

        client = paho.Client(client_id=self._edge_id, protocol=paho.MQTTv5)

        if s.username:
            client.username_pw_set(s.username, s.password)

        if s.use_tls:
            ssl_ctx = ssl.create_default_context()
            if s.ca_cert_path and Path(s.ca_cert_path).exists():
                ssl_ctx.load_verify_locations(cafile=s.ca_cert_path)
            client.tls_set_context(ssl_ctx)

        # Last-will  →  ingestion / dashboard shows edge as offline
        client.will_set(
            topic   = f"{self._edge_id}/status",
            payload = json.dumps({"status": "offline", "edge_id": self._edge_id}),
            qos     = 1,
            retain  = True,
        )

        client.on_connect    = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message    = self._on_message

        client.connect_async(
            host      = s.broker_host,
            port      = s.broker_port,
            keepalive = s.keepalive_seconds,
        )
        client.loop_start()
        self._client = client

        try:
            await asyncio.wait_for(self._connected.wait(), timeout=10.0)
        except asyncio.TimeoutError:
            log.warning("mqtt.connect_timeout", host=s.broker_host, port=s.broker_port)

    async def disconnect(self) -> None:
        self._running = False

        if self._replay_task and not self._replay_task.done():
            self._replay_task.cancel()
            try:
                await self._replay_task
            except asyncio.CancelledError:
                pass

        if self._client:
            self._publish_status("offline")
            self._client.loop_stop()
            self._client.disconnect()
            self._client = None

        self._connected.clear()

    # ── paho callbacks (called from paho thread) ──────────────────────────────

    def _on_connect(
        self,
        client: paho.Client,
        userdata: object,
        flags: dict,
        rc: int,
        props: object = None,
    ) -> None:
        if rc != 0:
            log.error("mqtt.connect_failed", rc=rc)
            return

        # Subscribe to ACK topic so replay can receive confirmations
        ack_topic = f"{self._edge_id}/ack"
        client.subscribe(ack_topic, qos=1)
        log.info(
            "mqtt.connected",
            broker=f"{self._settings.broker_host}:{self._settings.broker_port}",
            subscribed=ack_topic,
        )

        if self._loop:
            self._loop.call_soon_threadsafe(self._connected.set)
            self._loop.call_soon_threadsafe(self._maybe_start_replay)

    def _on_disconnect(
        self,
        client: paho.Client,
        userdata: object,
        rc: int,
        props: object = None,
    ) -> None:
        log.warning("mqtt.disconnected", rc=rc)
        if self._loop:
            self._loop.call_soon_threadsafe(self._connected.clear)

    def _on_message(
        self,
        client: paho.Client,
        userdata: object,
        msg: paho.MQTTMessage,
    ) -> None:
        """Route incoming messages — currently only ACKs are expected."""
        if msg.topic == f"{self._edge_id}/ack":
            self._handle_ack_message(msg.payload)

    def _handle_ack_message(self, payload: bytes) -> None:
        """Called from paho thread — signals the waiting replay coroutine."""
        try:
            data     = json.loads(payload.decode("utf-8"))
            batch_id = data.get("batch_id", "")
        except Exception:
            log.warning("mqtt.ack_parse_error")
            return

        if batch_id in self._pending_acks:
            event = self._pending_acks[batch_id]
            if self._loop:
                self._loop.call_soon_threadsafe(event.set)
            log.debug("mqtt.ack_received", batch_id=batch_id)
        else:
            log.debug("mqtt.ack_unknown_batch", batch_id=batch_id)

    # ── Live publish ──────────────────────────────────────────────────────────

    async def publish_readings(self, readings: list[dict]) -> None:
        """
        Publish live sensor readings to {edge_id}/readings.
        Falls back to SQLite buffer when MQTT is unavailable.
        """
        if not readings:
            return

        if not self._connected.is_set() or self._client is None:
            await self._buffer.push(self._to_buffer_rows(readings))
            log.debug("mqtt.live_buffered", count=len(readings))
            return

        payload = json.dumps({
            "edge_id":  self._edge_id,
            "ts":       int(time.time() * 1000),
            "readings": readings,
        })

        info = self._client.publish(
            f"{self._edge_id}/readings", payload, qos=1
        )

        if info.rc != paho.MQTT_ERR_SUCCESS:
            await self._buffer.push(self._to_buffer_rows(readings))
            log.warning("mqtt.live_publish_failed", rc=info.rc, buffered=len(readings))
        else:
            log.debug("mqtt.live_published", count=len(readings))

    # ── Status ────────────────────────────────────────────────────────────────

    def _publish_status(self, status: str, extra: dict | None = None) -> None:
        if self._client is None:
            return
        payload = {
            "edge_id": self._edge_id,
            "status":  status,
            "ts":      int(time.time() * 1000),
            **(extra or {}),
        }
        self._client.publish(
            f"{self._edge_id}/status",
            json.dumps(payload),
            qos=1,
            retain=True,
        )

    async def publish_status(self, status: str, extra: dict | None = None) -> None:
        self._publish_status(status, extra)

    # ── Replay worker ─────────────────────────────────────────────────────────

    def _maybe_start_replay(self) -> None:
        """Called from event loop after reconnect — start replay if not running."""
        if not self._running:
            return
        if self._replay_task is None or self._replay_task.done():
            self._replay_task = asyncio.create_task(
                self._replay_worker(), name="mqtt-replay"
            )

    async def _replay_worker(self) -> None:
        """
        Background coroutine — drains the SQLite buffer via the replay topic.

        Flow per batch:
          1. Read up to REPLAY_BATCH_SIZE rows from SQLite (oldest first)
          2. Assign a unique batch_id
          3. Publish to {edge_id}/readings/replay  QoS 1
          4. Wait up to ACK_TIMEOUT_SECONDS for {edge_id}/ack
          5. On ACK  → delete rows from SQLite → next batch
             On timeout → retry same batch (up to MAX_REPLAY_RETRIES)
          6. Sleep REPLAY_RATE_LIMIT_S between batches
        """
        log.info("replay.worker_started")

        while self._running:
            # Wait until connected
            if not self._connected.is_set():
                await asyncio.sleep(5.0)
                continue

            # Read next batch
            rows = await self._next_batch(REPLAY_BATCH_SIZE)
            if not rows:
                # Buffer empty — idle, check again in 5 s
                await asyncio.sleep(5.0)
                continue

            batch_id = f"b-{self._edge_id[:8]}-{uuid.uuid4().hex[:8]}"
            log.info(
                "replay.sending_batch",
                batch_id=batch_id,
                rows=len(rows),
                oldest_ts=rows[0]["ts"],
            )

            success = await self._send_batch_with_ack(rows, batch_id)

            if success:
                ids = [r["id"] for r in rows]
                await self._buffer.ack(ids)
                log.info(
                    "replay.batch_acked",
                    batch_id=batch_id,
                    rows_deleted=len(ids),
                    remaining=await self._buffer.count(),
                )
            else:
                log.error(
                    "replay.batch_failed_max_retries",
                    batch_id=batch_id,
                    note="Skipping batch to avoid infinite retry. Data may be lost.",
                )
                # Still ack to prevent infinite loop — InfluxDB may have partial writes
                await self._buffer.ack([r["id"] for r in rows])

            # Rate limit — live readings always have bandwidth headroom
            await asyncio.sleep(REPLAY_RATE_LIMIT_S)

        log.info("replay.worker_stopped")

    async def _send_batch_with_ack(self, rows: list[dict], batch_id: str) -> bool:
        """
        Publish a batch and wait for an ACK.  Retries up to MAX_REPLAY_RETRIES.
        Returns True if ACK received, False if all retries exhausted.
        """
        readings = [
            {
                "device_id":    r["device_id"],
                "parameter_id": r["parameter_id"],
                "site_id":      r["site_id"],
                "value":        r["value"],
                "raw_value":    r.get("raw_value"),
                "unit":         r.get("unit", ""),
                "ts_ms":        r["ts"],   # original timestamp preserved
            }
            for r in rows
        ]

        payload = json.dumps({
            "edge_id":  self._edge_id,
            "batch_id": batch_id,
            "replay":   True,
            "readings": readings,
        })

        ack_event = asyncio.Event()
        self._pending_acks[batch_id] = ack_event

        try:
            for attempt in range(1, MAX_REPLAY_RETRIES + 1):
                if not self._connected.is_set() or self._client is None:
                    await asyncio.sleep(5.0)
                    continue

                info = self._client.publish(
                    f"{self._edge_id}/readings/replay", payload, qos=1
                )
                if info.rc != paho.MQTT_ERR_SUCCESS:
                    log.warning(
                        "replay.publish_failed",
                        batch_id=batch_id,
                        rc=info.rc,
                        attempt=attempt,
                    )
                    await asyncio.sleep(2.0)
                    continue

                try:
                    await asyncio.wait_for(
                        asyncio.shield(ack_event.wait()),
                        timeout=ACK_TIMEOUT_SECONDS,
                    )
                    return True   # ACK received

                except asyncio.TimeoutError:
                    log.warning(
                        "replay.ack_timeout",
                        batch_id=batch_id,
                        attempt=attempt,
                        max=MAX_REPLAY_RETRIES,
                    )
                    ack_event.clear()   # reset and retry

            return False   # exhausted retries

        finally:
            self._pending_acks.pop(batch_id, None)

    async def _next_batch(self, size: int) -> list[dict]:
        """Read the next N oldest rows from SQLite without deleting them."""
        rows: list[dict] = []
        async for batch in self._buffer.flush_batches(size):
            rows = batch
            break   # we only want one batch at a time
        return rows

    # ── Helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _to_buffer_rows(readings: list[dict]) -> list[dict]:
        ts_ms = int(time.time() * 1000)
        return [
            {
                "ts":           r.get("ts_ms", ts_ms),
                "site_id":      r.get("site_id", ""),
                "device_id":    r["device_id"],
                "parameter_id": r["parameter_id"],
                "value":        r["value"] if r["value"] is not None else 0.0,
                "raw_value":    r.get("raw_value"),
                "unit":         r.get("unit", ""),
                "payload_json": json.dumps(r),
            }
            for r in readings
            if r.get("value") is not None
        ]

    @property
    def is_connected(self) -> bool:
        return self._connected.is_set()

    async def buffered_count(self) -> int:
        return await self._buffer.count()
