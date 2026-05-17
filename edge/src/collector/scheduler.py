"""
Polling Scheduler
-----------------
Manages one asyncio task per active device.  Each task polls all of that
device's parameters on its own interval and hands readings to the MQTT
publisher.

Hot-reload:
    When the config changes (new MQTT retained message), the scheduler
    reconciles the new device and connection lists:
      - New connections → DriverManager opens a driver
      - Removed connections → DriverManager closes the driver
      - Changed connections → DriverManager restarts the driver
      - New devices → start a new polling task
      - Removed / deactivated devices → cancel the task
      - Interval / connection_id / parameter log_to_influx changed → cancel + restart
    No process restart needed.

Config payload (v2):
    The config dict carries a top-level `connections[]` array plus a
    per-device `connection_id` field.  The DriverManager maintains one
    driver per connection; each device poll is routed to the correct
    driver via `device.connection_id`.

Architecture:
    ┌──────────────────────────────────────────────────────────────────┐
    │  PollingScheduler                                                │
    │   ├─ _driver_manager: DriverManager                              │
    │   │     └─ {connection_id → ModbusDriver}  (one per PLC)         │
    │   ├─ _tasks:   {device_id → asyncio.Task}                        │
    │   ├─ _configs: {device_id → DeviceConfig}                        │
    │   └─ on_config_change(config_dict) ← called by ConfigSyncService │
    └──────────────────────────────────────────────────────────────────┘
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional

import structlog

from ..mqtt.publisher import MQTTPublisher

if TYPE_CHECKING:
    from .driver_manager import DriverManager

log = structlog.get_logger(__name__)


# ── Config snapshots ──────────────────────────────────────────────────────────

@dataclass(frozen=True)
class ConnectionConfig:
    """
    Mirrors one entry in the config payload's `connections[]` array.
    Passed to DriverManager so it can open/close protocol drivers.
    """
    id:          str
    name:        str
    protocol:    str   # modbus_tcp | ethernet_ip | opc_ua
    host:        str
    port:        int
    unit_id:     int
    timeout_ms:  int
    retry_count: int


@dataclass
class ParameterConfig:
    id: str
    logical_name: str
    plc_tag_path: str
    unit: str
    scaling_factor: float
    offset_value: float
    is_ml_feature: bool
    log_to_influx: bool = True


@dataclass
class DeviceConfig:
    id: str
    name: str
    site_id: str
    connection_id: Optional[str]        # FK into ConnectionConfig.id
    poll_interval_seconds: int
    is_active: bool
    parameters: list[ParameterConfig] = field(default_factory=list)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, DeviceConfig):
            return False
        return (
            self.id == other.id
            and self.connection_id == other.connection_id
            and self.poll_interval_seconds == other.poll_interval_seconds
            and self.is_active == other.is_active
            and [
                (
                    p.id,
                    p.plc_tag_path,
                    p.scaling_factor,
                    p.offset_value,
                    p.log_to_influx,
                )
                for p in self.parameters
            ]
            == [
                (
                    p.id,
                    p.plc_tag_path,
                    p.scaling_factor,
                    p.offset_value,
                    p.log_to_influx,
                )
                for p in other.parameters
            ]
        )


def _parse_config(
    config_dict: dict,
) -> tuple[str, dict[str, ConnectionConfig], dict[str, DeviceConfig]]:
    """
    Extract site_id, connection map, and device map from a v2 config payload.

    Returns:
        (site_id, connections_by_id, active_devices_by_id)
    """
    site_id = config_dict.get("site_id", "unknown")

    # ── Connections ───────────────────────────────────────────────────────────
    connections: dict[str, ConnectionConfig] = {}
    for c in config_dict.get("connections", []):
        conn = ConnectionConfig(
            id=c["id"],
            name=c.get("name", c["id"]),
            protocol=c.get("protocol", "modbus_tcp"),
            host=c.get("host", ""),
            port=int(c.get("port", 502)),
            unit_id=int(c.get("unit_id", 1)),
            timeout_ms=int(c.get("timeout_ms", 3000)),
            retry_count=int(c.get("retry_count", 3)),
        )
        connections[conn.id] = conn

    # ── Devices ───────────────────────────────────────────────────────────────
    devices: dict[str, DeviceConfig] = {}
    for d in config_dict.get("devices", []):
        if not d.get("is_active", True):
            continue
        params = [
            ParameterConfig(
                id=p["id"],
                logical_name=p.get("logical_name", ""),
                plc_tag_path=p.get("plc_tag_path", ""),
                unit=p.get("unit", ""),
                scaling_factor=float(p.get("scaling_factor", 1.0)),
                offset_value=float(p.get("offset_value", 0.0)),
                is_ml_feature=p.get("is_ml_feature", False),
                log_to_influx=bool(p.get("log_to_influx", True)),
            )
            for p in d.get("parameters", [])
            if p.get("plc_tag_path")
        ]
        dc = DeviceConfig(
            id=d["id"],
            name=d.get("name", d["id"]),
            site_id=site_id,
            connection_id=d.get("connection_id"),
            poll_interval_seconds=int(d.get("poll_interval_seconds", 10)),
            is_active=True,
            parameters=params,
        )
        devices[dc.id] = dc

    return site_id, connections, devices


# ── Scheduler ─────────────────────────────────────────────────────────────────

class PollingScheduler:
    """
    Manages per-device asyncio polling tasks and delegates driver lifecycle
    to DriverManager.
    """

    def __init__(
        self,
        driver_manager: "DriverManager",
        publisher: MQTTPublisher,
    ) -> None:
        self._driver_manager = driver_manager
        self._publisher = publisher
        self._tasks: dict[str, asyncio.Task] = {}
        self._configs: dict[str, DeviceConfig] = {}
        self._site_id: str = "unknown"
        self._running = False

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    async def start(self) -> None:
        self._running = True
        log.info("scheduler.started")

    async def stop(self) -> None:
        self._running = False
        await self._cancel_all()
        log.info("scheduler.stopped")

    # ── Config hot-reload ─────────────────────────────────────────────────────

    def on_config_change(self, config_dict: dict) -> None:
        """
        Called by ConfigSyncService (from the event loop) when a new config
        arrives.  Schedules reconciliation as a coroutine so it runs on the
        asyncio event loop without blocking the MQTT thread.
        """
        loop = asyncio.get_event_loop()
        if loop.is_running():
            asyncio.ensure_future(self._reconcile(config_dict))
        else:
            loop.run_until_complete(self._reconcile(config_dict))

    async def _reconcile(self, config_dict: dict) -> None:
        """
        1. Parse the new config.
        2. Hand connection changes to DriverManager.
        3. Start / stop / restart device polling tasks.
        """
        site_id, new_connections, new_configs = _parse_config(config_dict)
        self._site_id = site_id

        # ── 1. Reconcile PLC connections (DriverManager handles open/close) ──
        await self._driver_manager.reconcile(new_connections)

        # ── 2. Reconcile device polling tasks ─────────────────────────────────
        current_ids = set(self._tasks.keys())
        new_ids = set(new_configs.keys())

        to_stop  = current_ids - new_ids
        to_start = new_ids - current_ids
        to_check = current_ids & new_ids

        for device_id in to_stop:
            await self._cancel_task(device_id)
            del self._configs[device_id]
            log.info("scheduler.device_removed", device_id=device_id)

        for device_id in to_check:
            old = self._configs[device_id]
            new = new_configs[device_id]
            if old != new:
                await self._cancel_task(device_id)
                self._configs[device_id] = new
                self._start_task(new)
                log.info(
                    "scheduler.device_reloaded",
                    device_id=device_id,
                    name=new.name,
                    connection_id=new.connection_id,
                )

        for device_id in to_start:
            dc = new_configs[device_id]
            self._configs[device_id] = dc
            self._start_task(dc)
            log.info(
                "scheduler.device_started",
                device_id=device_id,
                name=dc.name,
                connection_id=dc.connection_id,
                interval=dc.poll_interval_seconds,
                param_count=len(dc.parameters),
            )

        log.info(
            "scheduler.reconciled",
            active_devices=len(self._tasks),
            active_connections=self._driver_manager.active_count,
            connected_plcs=self._driver_manager.connected_count,
            site_id=site_id,
        )

    # ── Task management ───────────────────────────────────────────────────────

    def _start_task(self, device: DeviceConfig) -> None:
        task = asyncio.create_task(
            self._poll_loop(device),
            name=f"poll-{device.id[:8]}",
        )
        task.add_done_callback(lambda t: self._on_task_done(device.id, t))
        self._tasks[device.id] = task

    async def _cancel_task(self, device_id: str) -> None:
        task = self._tasks.pop(device_id, None)
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    async def _cancel_all(self) -> None:
        for device_id in list(self._tasks.keys()):
            await self._cancel_task(device_id)

    def _on_task_done(self, device_id: str, task: asyncio.Task) -> None:
        if task.cancelled():
            return
        exc = task.exception()
        if exc:
            log.error(
                "scheduler.task_crashed",
                device_id=device_id,
                error=str(exc),
                exc_info=exc,
            )
            if self._running and device_id in self._configs:
                asyncio.get_event_loop().call_later(
                    5.0,
                    lambda: self._start_task(self._configs[device_id])
                    if device_id in self._configs
                    else None,
                )

    # ── Polling loop ──────────────────────────────────────────────────────────

    async def _poll_loop(self, device: DeviceConfig) -> None:
        """Continuously poll all parameters for a single device on its interval."""
        log.info(
            "scheduler.poll_loop_start",
            device_id=device.id,
            name=device.name,
            connection_id=device.connection_id,
            interval=device.poll_interval_seconds,
        )

        while True:
            cycle_start = time.monotonic()
            # Use latest config each cycle (hot-reload may update _configs in place).
            current = self._configs.get(device.id, device)

            try:
                await self._poll_once(current)
            except Exception as exc:
                log.warning(
                    "scheduler.poll_error",
                    device_id=device.id,
                    name=device.name,
                    error=str(exc),
                )

            elapsed = time.monotonic() - cycle_start
            sleep_for = max(0.0, current.poll_interval_seconds - elapsed)
            await asyncio.sleep(sleep_for)

    async def _poll_once(self, device: DeviceConfig) -> None:
        """
        Route to the correct PLC driver via connection_id, read all
        parameters, and publish successful readings.
        """
        driver = self._driver_manager.get_driver(device.connection_id)

        if driver is None:
            log.warning(
                "scheduler.no_driver",
                device_id=device.id,
                connection_id=device.connection_id,
                note="connection_id not in DriverManager — skipping poll",
            )
            return

        if not driver.is_connected:
            if not await driver.ensure_connected():
                log.warning(
                    "scheduler.driver_disconnected",
                    device_id=device.id,
                    connection_id=device.connection_id,
                )
                return

        param_by_id = {p.id: p for p in device.parameters}
        raw_params = [
            {
                "id":             p.id,
                "logical_name":   p.logical_name,
                "plc_tag_path":   p.plc_tag_path,
                "unit":           p.unit,
                "scaling_factor": p.scaling_factor,
                "offset_value":   p.offset_value,
            }
            for p in device.parameters
        ]

        results = await driver.read_parameters(raw_params)

        readings = []
        for r in results:
            if r["value"] is None:
                continue
            cfg = param_by_id.get(r["id"])
            readings.append(
                {
                    "device_id":     device.id,
                    "parameter_id":  r["id"],
                    "logical_name":  r["logical_name"],
                    "site_id":       self._site_id,
                    "value":         r["value"],
                    "raw_value":     r["raw_value"],
                    "unit":          r["unit"],
                    "ts_ms":         r["ts_ms"],
                    "log_to_influx": cfg.log_to_influx if cfg else True,
                }
            )

        if readings:
            await self._publisher.publish_readings(readings)
            log.debug(
                "scheduler.polled",
                device_id=device.id,
                name=device.name,
                connection_id=device.connection_id,
                ok=len(readings),
                failed=len(results) - len(readings),
            )

    # ── Status ────────────────────────────────────────────────────────────────

    @property
    def active_device_count(self) -> int:
        return len(self._tasks)

    @property
    def device_ids(self) -> list[str]:
        return list(self._tasks.keys())
