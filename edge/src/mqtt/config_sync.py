"""
Config Sync Service
-------------------
Subscribes to the cloud-pushed device configuration via MQTT retained messages.

MQTT Topic:
    {edge_id}/config   (retained, QoS 1)

The cloud publishes a new retained message to this topic whenever device
configuration changes (new device added, parameter changed, etc.).  The edge
receives it immediately on every (re)connect thanks to MQTT retained message
semantics, so no polling is needed.

Config payload (JSON):
    {
        "config_version": 42,
        "site_id": "...",
        "devices": [
            {
                "id": "...",
                "name": "Motor 01 — Line A",
                "poll_interval_seconds": 10,
                "is_active": true,
                "parameters": [
                    {
                        "id": "...",
                        "logical_name": "motor_current",
                        "plc_tag_path": "HR:1000:FLOAT32",
                        "unit": "A",
                        "scaling_factor": 1.0,
                        "offset_value": 0.0,
                        "is_ml_feature": true
                    },
                    ...
                ]
            }
        ]
    }

When a new config arrives the service:
  1. Validates the payload (version > current, required fields present)
  2. Persists it to the SQLite cache (survives restart + offline boot)
  3. Calls the registered on_config_change callback so the scheduler
     can hot-reload without restarting the process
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

from ..buffer.sqlite_buffer import SQLiteBuffer
from ..config.settings import MQTTSettings

log = structlog.get_logger(__name__)

# Type alias for the config-change callback
ConfigChangeCallback = Callable[[dict], None]


class ConfigSyncService:
    """
    Lightweight MQTT subscriber dedicated to the config topic.
    Runs a separate paho client from the publisher so the loops are isolated.
    """

    def __init__(
        self,
        settings: MQTTSettings,
        edge_id: str,
        buffer: SQLiteBuffer,
        on_config_change: Optional[ConfigChangeCallback] = None,
    ) -> None:
        self._settings = settings
        self._edge_id = edge_id
        self._buffer = buffer
        self._on_config_change = on_config_change
        self._client: Optional[paho.Client] = None
        self._current_version: int = 0
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._config_received = asyncio.Event()

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    async def start(self) -> None:
        """
        Connect to broker and subscribe to the config topic.
        Also loads the cached config from SQLite so it's immediately available
        to callers even before the MQTT message arrives.
        """
        self._loop = asyncio.get_running_loop()

        # Load cached config first (offline-start support)
        cached_config, cached_version = await self._buffer.load_config()
        if cached_config:
            self._current_version = cached_version
            log.info(
                "config_sync.loaded_from_cache",
                version=cached_version,
                device_count=len(cached_config.get("devices", [])),
            )
            # Notify scheduler with cached config immediately
            if self._on_config_change:
                self._on_config_change(cached_config)
            self._config_received.set()

        # Now connect to MQTT for live updates
        s = self._settings
        client_id = f"{self._edge_id}-config-sync"
        client = paho.Client(client_id=client_id, protocol=paho.MQTTv5)

        if s.username:
            client.username_pw_set(s.username, s.password)

        if s.use_tls:
            ssl_ctx = ssl.create_default_context()
            if s.ca_cert_path and Path(s.ca_cert_path).exists():
                ssl_ctx.load_verify_locations(cafile=s.ca_cert_path)
            client.tls_set_context(ssl_ctx)

        client.on_connect = self._on_connect
        client.on_message = self._on_message
        client.on_disconnect = self._on_disconnect

        client.connect_async(
            host=s.broker_host,
            port=s.broker_port,
            keepalive=s.keepalive_seconds,
        )
        client.loop_start()
        self._client = client

        log.info(
            "config_sync.started",
            broker=f"{s.broker_host}:{s.broker_port}",
            topic=f"{self._edge_id}/config",
        )

    async def stop(self) -> None:
        if self._client:
            self._client.loop_stop()
            self._client.disconnect()
            self._client = None

    async def wait_for_config(self, timeout: float = 30.0) -> bool:
        """
        Block until a config has been received (from cache or MQTT).
        Returns True if config arrived, False on timeout.
        """
        try:
            await asyncio.wait_for(self._config_received.wait(), timeout=timeout)
            return True
        except asyncio.TimeoutError:
            return False

    # ── Callbacks (called from paho thread) ───────────────────────────────────

    def _on_connect(
        self,
        client: paho.Client,
        userdata: object,
        flags: dict,
        rc: int,
        props: object = None,
    ) -> None:
        if rc == 0:
            topic = f"{self._edge_id}/config"
            client.subscribe(topic, qos=1)
            log.info("config_sync.subscribed", topic=topic)
            test_topic = f"{self._edge_id}/cmd/test-connection"
            client.subscribe(test_topic, qos=1)
            log.info("config_sync.subscribed", topic=test_topic)
        else:
            log.error("config_sync.connect_failed", rc=rc)

    def _on_disconnect(
        self,
        client: paho.Client,
        userdata: object,
        rc: int,
        props: object = None,
    ) -> None:
        log.warning("config_sync.disconnected", rc=rc)

    def _on_message(
        self,
        client: paho.Client,
        userdata: object,
        msg: paho.MQTTMessage,
    ) -> None:
        if msg.topic == f"{self._edge_id}/cmd/test-connection":
            self._handle_test_command(msg.payload)
        else:
            # Config topic — existing logic
            if not msg.payload:
                log.warning("config_sync.empty_payload")
                return
            try:
                payload = json.loads(msg.payload.decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                log.error("config_sync.invalid_json", error=str(exc))
                return
            if "config_version" not in payload or "devices" not in payload:
                log.error(
                    "config_sync.missing_required_fields",
                    received_keys=list(payload.keys()),
                )
                return
            incoming_version: int = payload["config_version"]
            if incoming_version <= self._current_version:
                log.debug(
                    "config_sync.version_stale",
                    incoming=incoming_version,
                    current=self._current_version,
                )
                return
            log.info(
                "config_sync.new_config",
                version=incoming_version,
                previous=self._current_version,
                device_count=len(payload.get("devices", [])),
            )
            self._current_version = incoming_version
            if self._loop:
                asyncio.run_coroutine_threadsafe(
                    self._handle_new_config(payload, incoming_version),
                    self._loop,
                )

    def _handle_test_command(self, payload: bytes) -> None:
        """Called from paho thread — schedule the async test runner."""
        try:
            data = json.loads(payload.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            log.error("config_sync.test_command_invalid_json")
            return

        test_id = data.get("test_id")
        host    = data.get("host")
        port    = int(data.get("port", 502))
        timeout_ms = int(data.get("timeout_ms", 3000))

        if not test_id or not host:
            log.error("config_sync.test_command_missing_fields", data=data)
            return

        log.info("config_sync.test_command_received", test_id=test_id, host=host, port=port)

        if self._loop:
            asyncio.run_coroutine_threadsafe(
                self._run_and_publish_test(test_id, host, port, timeout_ms),
                self._loop,
            )

    async def _run_and_publish_test(
        self, test_id: str, host: str, port: int, timeout_ms: int
    ) -> None:
        from ..collector.connection_tester import run_connection_test
        result = await run_connection_test(host, port, timeout_ms)

        payload_str = json.dumps({"test_id": test_id, **result})

        if self._client is not None:
            self._client.publish(
                f"{self._edge_id}/status/test-result",
                payload_str,
                qos=1,
                retain=False,
            )
            log.info(
                "config_sync.test_result_published",
                test_id=test_id,
                icmp_ok=result.get("icmp_ok"),
                tcp_ok=result.get("tcp_ok"),
            )
        else:
            log.error("config_sync.test_result_publish_failed_no_client", test_id=test_id)

    async def _handle_new_config(self, config: dict, version: int) -> None:
        """Async continuation: save to cache and call the change callback."""
        await self._buffer.save_config(config, version)

        if self._on_config_change:
            try:
                self._on_config_change(config)
            except Exception as exc:
                log.error(
                    "config_sync.callback_error",
                    error=str(exc),
                    exc_info=True,
                )

        self._config_received.set()

    # ── Properties ────────────────────────────────────────────────────────────

    @property
    def current_version(self) -> int:
        return self._current_version

    def register_callback(self, callback: ConfigChangeCallback) -> None:
        """Register or replace the config-change callback."""
        self._on_config_change = callback
