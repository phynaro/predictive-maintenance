"""
MQTT Handler — Ingestion Service (Cloud Side)
---------------------------------------------
Subscribes to two topic patterns:

  +/readings          — live readings from any edge (QoS 1)
  +/readings/replay   — buffered catch-up batches from any edge (QoS 1)

For LIVE readings:
  Parse → write to InfluxDB.
  No ACK published.  InfluxDB timestamp upsert handles any rare duplicate.

For REPLAY batches:
  Parse → write to InfluxDB → publish ACK to {edge_id}/ack.
  ACK is published ONLY after InfluxDB confirms the write.
  This is the guarantee that lets the edge safely delete its SQLite rows.

ACK payload:
  {
    "batch_id":    "b-edge001-a3f9c2",
    "status":      "ok" | "partial" | "error",
    "rows_written": 100,
    "ts":          1747382400000
  }
"""

from __future__ import annotations

import asyncio
import json
import ssl
import time
from pathlib import Path
from typing import Callable, Optional

import paho.mqtt.client as paho
import structlog

from .influx_writer import InfluxWriter
from .settings import Settings

log = structlog.get_logger(__name__)

# Wildcard topics  (+  = single-level wildcard in MQTT)
TOPIC_LIVE   = "+/readings"
TOPIC_REPLAY = "+/readings/replay"


class MQTTHandler:
    """
    Cloud-side MQTT subscriber that feeds data into InfluxDB and
    publishes ACKs for replay batches.
    """

    def __init__(self, settings: Settings, writer: InfluxWriter) -> None:
        self._settings = settings
        self._writer   = writer
        self._client:  Optional[paho.Client] = None
        self._loop:    Optional[asyncio.AbstractEventLoop] = None
        self._connected = asyncio.Event()

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        s = self._settings

        client = paho.Client(
            client_id = s.mqtt_client_id,
            protocol  = paho.MQTTv5,
        )

        if s.mqtt_username:
            client.username_pw_set(s.mqtt_username, s.mqtt_password)

        if s.mqtt_use_tls:
            ssl_ctx = ssl.create_default_context()
            ca = s.mqtt_ca_cert_path
            if ca and Path(ca).exists():
                ssl_ctx.load_verify_locations(cafile=ca)
            client.tls_set_context(ssl_ctx)

        client.on_connect    = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message    = self._on_message

        client.connect_async(
            host      = s.mqtt_broker_host,
            port      = s.mqtt_broker_port,
            keepalive = s.mqtt_keepalive,
        )
        client.loop_start()
        self._client = client

        try:
            await asyncio.wait_for(self._connected.wait(), timeout=15.0)
        except asyncio.TimeoutError:
            log.warning(
                "mqtt_handler.connect_timeout",
                host=s.mqtt_broker_host,
                port=s.mqtt_broker_port,
            )

    async def stop(self) -> None:
        if self._client:
            self._client.loop_stop()
            self._client.disconnect()
            self._client = None
        self._connected.clear()
        log.info("mqtt_handler.stopped")

    # ── paho callbacks ────────────────────────────────────────────────────────

    def _on_connect(
        self,
        client: paho.Client,
        userdata: object,
        flags: dict,
        rc: int,
        props: object = None,
    ) -> None:
        if rc != 0:
            log.error("mqtt_handler.connect_failed", rc=rc)
            return

        client.subscribe(TOPIC_LIVE,   qos=1)
        client.subscribe(TOPIC_REPLAY, qos=1)
        log.info(
            "mqtt_handler.connected",
            subscribed=[TOPIC_LIVE, TOPIC_REPLAY],
        )

        if self._loop:
            self._loop.call_soon_threadsafe(self._connected.set)

    def _on_disconnect(
        self,
        client: paho.Client,
        userdata: object,
        rc: int,
        props: object = None,
    ) -> None:
        log.warning("mqtt_handler.disconnected", rc=rc)
        if self._loop:
            self._loop.call_soon_threadsafe(self._connected.clear)

    def _on_message(
        self,
        client: paho.Client,
        userdata: object,
        msg: paho.MQTTMessage,
    ) -> None:
        """Route incoming messages to the appropriate asyncio handler."""
        topic = msg.topic

        if self._loop is None:
            return

        if topic.endswith("/readings/replay"):
            asyncio.run_coroutine_threadsafe(
                self._handle_replay(topic, msg.payload), self._loop
            )
        elif topic.endswith("/readings"):
            asyncio.run_coroutine_threadsafe(
                self._handle_live(topic, msg.payload), self._loop
            )

    # ── Message handlers ──────────────────────────────────────────────────────

    async def _handle_live(self, topic: str, raw: bytes) -> None:
        """
        Process a live readings message.
        Write to InfluxDB.  No ACK — fire and forget.
        """
        try:
            payload  = json.loads(raw)
            edge_id  = payload.get("edge_id", topic.split("/")[0])
            readings = self._readings_for_influx(
                self._enrich(payload.get("readings", []), edge_id)
            )

            if readings:
                await self._writer.write(readings)
                log.debug(
                    "ingestion.live_written",
                    edge_id = edge_id,
                    count   = len(readings),
                )
        except Exception as exc:
            log.error("ingestion.live_error", topic=topic, error=str(exc), exc_info=True)

    async def _handle_replay(self, topic: str, raw: bytes) -> None:
        """
        Process a replay batch.
        Write to InfluxDB FIRST, then publish ACK.
        The edge only deletes its SQLite rows after it receives the ACK.
        """
        edge_id  = topic.split("/")[0]
        batch_id = "unknown"
        status   = "error"
        written  = 0

        try:
            payload  = json.loads(raw)
            batch_id = payload.get("batch_id", "unknown")
            readings = self._readings_for_influx(
                self._enrich(payload.get("readings", []), edge_id)
            )

            if readings:
                written = await self._writer.write(readings)
                status  = "ok"
                log.info(
                    "ingestion.replay_written",
                    edge_id  = edge_id,
                    batch_id = batch_id,
                    count    = written,
                )
            else:
                status  = "ok"    # empty batch — nothing to write, still ACK
                written = 0

        except Exception as exc:
            log.error(
                "ingestion.replay_error",
                edge_id  = edge_id,
                batch_id = batch_id,
                error    = str(exc),
                exc_info = True,
            )
            status = "error"

        finally:
            # Always publish ACK — even on error — so the edge doesn't retry
            # indefinitely.  On partial / error the edge logs and moves on.
            self._publish_ack(edge_id, batch_id, status, written)

    # ── ACK publish ───────────────────────────────────────────────────────────

    def _publish_ack(
        self,
        edge_id:  str,
        batch_id: str,
        status:   str,
        written:  int,
    ) -> None:
        if self._client is None:
            log.error("mqtt_handler.ack_no_client", batch_id=batch_id)
            return

        ack_payload = json.dumps({
            "batch_id":    batch_id,
            "status":      status,
            "rows_written": written,
            "ts":          int(time.time() * 1000),
        })

        info = self._client.publish(
            topic   = f"{edge_id}/ack",
            payload = ack_payload,
            qos     = 1,
        )

        if info.rc == paho.MQTT_ERR_SUCCESS:
            log.debug(
                "ingestion.ack_published",
                edge_id  = edge_id,
                batch_id = batch_id,
                status   = status,
            )
        else:
            log.error(
                "ingestion.ack_publish_failed",
                edge_id  = edge_id,
                batch_id = batch_id,
                rc       = info.rc,
            )

    # ── Helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _enrich(readings: list[dict], edge_id: str) -> list[dict]:
        """Inject edge_id into each reading dict if not already present."""
        for r in readings:
            r.setdefault("edge_id", edge_id)
        return [r for r in readings if r.get("value") is not None]

    @staticmethod
    def _readings_for_influx(readings: list[dict]) -> list[dict]:
        """Drop readings explicitly marked as not stored in InfluxDB."""
        return [r for r in readings if r.get("log_to_influx", True) is not False]
