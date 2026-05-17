"""
API Service — MQTT Client
--------------------------
Two responsibilities:

  PUBLISH  — pushes retained config messages to {edge_id}/config whenever
             a device or its parameters change.

  SUBSCRIBE — listens to +/readings and fans out to asyncio queues that
              WebSocket connections are waiting on.

WebSocket fan-out:
  Each WS connection registers a queue keyed by site_id.
  When a reading arrives for that site, it's put on all matching queues.
  The WS handler pops from its queue and sends to the browser.
"""

from __future__ import annotations

import asyncio
import json
import ssl
import time
from collections import defaultdict
from pathlib import Path
from typing import Optional

import paho.mqtt.client as paho
import structlog

from .settings import Settings

log = structlog.get_logger(__name__)


class MQTTClient:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client:   Optional[paho.Client]               = None
        self._loop:     Optional[asyncio.AbstractEventLoop] = None
        self._connected = asyncio.Event()

        # site_id → list of asyncio.Queue (one per active WebSocket connection)
        self._ws_queues: dict[str, list[asyncio.Queue]] = defaultdict(list)

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    async def connect(self) -> None:
        self._loop = asyncio.get_running_loop()
        s = self._settings

        client = paho.Client(client_id=s.mqtt_client_id, protocol=paho.MQTTv5)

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
            keepalive = 60,
        )
        client.loop_start()
        self._client = client

        try:
            await asyncio.wait_for(self._connected.wait(), timeout=10.0)
        except asyncio.TimeoutError:
            log.warning("api_mqtt.connect_timeout", host=s.mqtt_broker_host)

    async def disconnect(self) -> None:
        if self._client:
            self._client.loop_stop()
            self._client.disconnect()
            self._client = None
        self._connected.clear()
        log.info("api_mqtt.disconnected")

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
            log.error("api_mqtt.connect_failed", rc=rc)
            return

        # Subscribe to all edge readings for WebSocket fan-out
        client.subscribe("+/readings", qos=1)
        # Subscribe to edge heartbeat/status messages
        client.subscribe("+/status", qos=1)
        # Subscribe to edge test-result responses
        client.subscribe("+/status/test-result", qos=1)
        log.info("api_mqtt.connected", subscribed="+/readings, +/status, +/status/test-result")

        if self._loop:
            self._loop.call_soon_threadsafe(self._connected.set)

    def _on_disconnect(
        self,
        client: paho.Client,
        userdata: object,
        rc: int,
        props: object = None,
    ) -> None:
        log.warning("api_mqtt.disconnected", rc=rc)
        if self._loop:
            self._loop.call_soon_threadsafe(self._connected.clear)

    def _on_message(
        self,
        client: paho.Client,
        userdata: object,
        msg: paho.MQTTMessage,
    ) -> None:
        if self._loop is None:
            return
        topic: str = msg.topic
        if topic.endswith("/status/test-result"):
            asyncio.run_coroutine_threadsafe(
                self._handle_test_result(msg.payload), self._loop
            )
        elif topic.endswith("/status"):
            edge_id = topic.split("/")[0]
            asyncio.run_coroutine_threadsafe(
                self._handle_status(edge_id, msg.payload), self._loop
            )
        else:
            asyncio.run_coroutine_threadsafe(
                self._fanout(msg.payload), self._loop
            )

    async def _fanout(self, raw: bytes) -> None:
        try:
            payload  = json.loads(raw)
            site_id  = None

            # Extract site_id from first reading
            readings = payload.get("readings", [])
            if readings:
                site_id = readings[0].get("site_id")

            if not site_id or site_id not in self._ws_queues:
                return

            message = {
                "edge_id":  payload.get("edge_id"),
                "ts":       payload.get("ts"),
                "readings": readings,
            }

            # Put on every queue registered for this site
            dead: list[asyncio.Queue] = []
            for q in list(self._ws_queues[site_id]):
                try:
                    q.put_nowait(message)
                except asyncio.QueueFull:
                    dead.append(q)   # slow consumer — drop

            for q in dead:
                self._ws_queues[site_id].remove(q)

        except Exception as exc:
            log.warning("api_mqtt.fanout_error", error=str(exc))

    async def _handle_status(self, edge_id: str, payload: bytes) -> None:
        """Update in-memory EdgeStatusStore and upsert edge_status DB row."""
        try:
            data = json.loads(payload.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            log.warning("api_mqtt.status_parse_error", edge_id=edge_id)
            return

        from .services.edge_status_store import get_edge_status_store
        snap = get_edge_status_store().upsert(edge_id, data)

        # Persist for cold-start recovery
        from datetime import datetime, timezone
        from .database import AsyncSessionLocal
        from .models import EdgeStatus
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        last_seen = datetime.fromtimestamp(snap.last_seen_at, tz=timezone.utc)
        stmt = pg_insert(EdgeStatus).values(
            edge_id=edge_id,
            status=snap.status,
            last_seen_at=last_seen,
            applied_config_version=snap.applied_config_version,
        ).on_conflict_do_update(
            index_elements=["edge_id"],
            set_={
                "status": snap.status,
                "last_seen_at": last_seen,
                "applied_config_version": snap.applied_config_version,
            },
        )
        try:
            async with AsyncSessionLocal() as session:
                await session.execute(stmt)
                await session.commit()
        except Exception as exc:
            log.warning("api_mqtt.status_db_upsert_failed", edge_id=edge_id, error=str(exc))

        log.debug("api_mqtt.edge_status_updated", edge_id=edge_id, status=snap.status)

    async def _handle_test_result(self, payload: bytes) -> None:
        """Store the edge test result so the polling endpoint can return it."""
        try:
            data = json.loads(payload.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            log.warning("api_mqtt.test_result_parse_error")
            return

        test_id = data.get("test_id")
        if not test_id:
            log.warning("api_mqtt.test_result_missing_test_id")
            return

        from .services.test_store import get_test_store
        get_test_store().complete(test_id, {
            "icmp_ok":    data.get("icmp_ok"),
            "tcp_ok":     data.get("tcp_ok"),
            "latency_ms": data.get("latency_ms"),
            "error":      data.get("error"),
        })
        log.info("api_mqtt.test_result_received", test_id=test_id,
                 icmp_ok=data.get("icmp_ok"), tcp_ok=data.get("tcp_ok"))

    # ── WebSocket queue registration ──────────────────────────────────────────

    def subscribe_ws(self, site_id: str, queue: asyncio.Queue) -> None:
        self._ws_queues[site_id].append(queue)
        log.debug("api_mqtt.ws_subscribed", site_id=site_id)

    def unsubscribe_ws(self, site_id: str, queue: asyncio.Queue) -> None:
        try:
            self._ws_queues[site_id].remove(queue)
        except ValueError:
            pass
        log.debug("api_mqtt.ws_unsubscribed", site_id=site_id)

    # ── Config publish ────────────────────────────────────────────────────────

    def publish_config(self, edge_id: str, config_payload: dict) -> bool:
        """
        Publish a retained config message to {edge_id}/config.
        The edge receives this immediately on every (re)connect.
        Returns True on success.
        """
        if self._client is None or not self._connected.is_set():
            log.error("api_mqtt.publish_config_no_connection", edge_id=edge_id)
            return False

        payload = json.dumps(config_payload)
        info = self._client.publish(
            topic   = f"{edge_id}/config",
            payload = payload,
            qos     = 1,
            retain  = True,   # retained → edge gets it on every reconnect
        )

        if info.rc == paho.MQTT_ERR_SUCCESS:
            log.info(
                "api_mqtt.config_published",
                edge_id        = edge_id,
                config_version = config_payload.get("config_version"),
                device_count   = len(config_payload.get("devices", [])),
            )
            return True
        else:
            log.error("api_mqtt.config_publish_failed", edge_id=edge_id, rc=info.rc)
            return False

    def publish_test_command(
        self,
        edge_id: str,
        test_id: str,
        host: str,
        port: int,
        timeout_ms: int,
    ) -> bool:
        """
        Send a one-shot (non-retained) test command to the edge.
        Returns True if the publish was accepted by paho.
        """
        if self._client is None or not self._connected.is_set():
            log.error("api_mqtt.test_command_no_connection", edge_id=edge_id)
            return False

        payload = json.dumps({
            "test_id":    test_id,
            "host":       host,
            "port":       port,
            "timeout_ms": timeout_ms,
        })
        info = self._client.publish(
            topic   = f"{edge_id}/cmd/test-connection",
            payload = payload,
            qos     = 1,
            retain  = False,
        )
        if info.rc == paho.MQTT_ERR_SUCCESS:
            log.info("api_mqtt.test_command_published",
                     edge_id=edge_id, test_id=test_id, host=host, port=port)
            return True
        log.error("api_mqtt.test_command_publish_failed", edge_id=edge_id, rc=info.rc)
        return False

    @property
    def is_connected(self) -> bool:
        return self._connected.is_set()


# ── Singleton ─────────────────────────────────────────────────────────────────

_mqtt_client: Optional[MQTTClient] = None


def get_mqtt_client() -> MQTTClient:
    """FastAPI dependency — returns the shared MQTT client."""
    if _mqtt_client is None:
        raise RuntimeError("MQTT client not initialised. Call init_mqtt_client() in lifespan.")
    return _mqtt_client


async def init_mqtt_client(settings: Settings) -> MQTTClient:
    global _mqtt_client
    _mqtt_client = MQTTClient(settings)
    await _mqtt_client.connect()
    return _mqtt_client


async def shutdown_mqtt_client() -> None:
    global _mqtt_client
    if _mqtt_client:
        await _mqtt_client.disconnect()
        _mqtt_client = None
