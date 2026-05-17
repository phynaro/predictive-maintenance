"""
Driver Manager
--------------
Maintains one protocol driver per PlcConnection and routes device polls to
the correct driver based on `device.connection_id`.

Hot-reload:
    When `reconcile()` is called with an updated connection map it:
      - Opens drivers for new connections
      - Closes drivers for removed connections
      - Restarts drivers whose host / port / protocol changed
      - Leaves unchanged drivers running

Protocol support:
    modbus_tcp   → ModbusDriver  (fully implemented)
    ethernet_ip  → stub (logs a warning, returns None for now)
    opc_ua       → stub (logs a warning, returns None for now)

Usage:
    dm = DriverManager()
    await dm.reconcile(connections)           # called by scheduler on config change
    driver = dm.get_driver(connection_id)     # called per device poll
    await dm.close_all()                      # called on graceful shutdown
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Optional

import structlog

from .modbus_driver import ModbusDriver
from .scheduler import ConnectionConfig

log = structlog.get_logger(__name__)

# Sentinel — tracks what we actually opened so we can detect changes
@dataclass(frozen=True)
class _DriverKey:
    protocol:   str
    host:       str
    port:       int
    unit_id:    int
    timeout_ms: int
    retry_count: int

    @classmethod
    def from_config(cls, c: ConnectionConfig) -> "_DriverKey":
        return cls(
            protocol=c.protocol,
            host=c.host,
            port=c.port,
            unit_id=c.unit_id,
            timeout_ms=c.timeout_ms,
            retry_count=c.retry_count,
        )


class DriverManager:
    """
    Lifecycle manager for one protocol driver per PlcConnection.

    Thread-safety: all public methods must be awaited from the same
    asyncio event loop that runs the polling tasks.
    """

    def __init__(self) -> None:
        # Maps connection_id → open driver (ModbusDriver or future types)
        self._drivers: dict[str, ModbusDriver] = {}
        # Tracks the key used to open each driver (for change detection)
        self._keys: dict[str, _DriverKey] = {}
        self._lock = asyncio.Lock()

    # ── Public API ────────────────────────────────────────────────────────────

    async def reconcile(self, connections: dict[str, ConnectionConfig]) -> None:
        """
        Diff `connections` against the current driver pool and apply changes.

        Called by PollingScheduler._reconcile() every time a new MQTT config
        message arrives.
        """
        async with self._lock:
            current_ids = set(self._drivers.keys())
            new_ids = set(connections.keys())

            to_close  = current_ids - new_ids
            to_open   = new_ids - current_ids
            to_check  = current_ids & new_ids

            # Close removed connections
            for cid in to_close:
                await self._close_driver(cid)
                log.info("driver_manager.connection_removed", connection_id=cid)

            # Restart changed connections
            for cid in to_check:
                new_key = _DriverKey.from_config(connections[cid])
                if self._keys.get(cid) != new_key:
                    await self._close_driver(cid)
                    await self._open_driver(cid, connections[cid])
                    log.info(
                        "driver_manager.connection_restarted",
                        connection_id=cid,
                        name=connections[cid].name,
                    )

            # Open new connections
            for cid in to_open:
                await self._open_driver(cid, connections[cid])
                log.info(
                    "driver_manager.connection_opened",
                    connection_id=cid,
                    name=connections[cid].name,
                    protocol=connections[cid].protocol,
                    host=connections[cid].host,
                    port=connections[cid].port,
                )

    def get_driver(self, connection_id: Optional[str]) -> Optional[ModbusDriver]:
        """
        Return the live driver for `connection_id`, or None if not found /
        not connected.

        The caller must check `driver.is_connected` before use.
        """
        if connection_id is None:
            return None
        return self._drivers.get(connection_id)

    async def close_all(self) -> None:
        """Disconnect every open driver — call during graceful shutdown."""
        async with self._lock:
            for cid in list(self._drivers.keys()):
                await self._close_driver(cid)
        log.info("driver_manager.all_closed")

    # ── Internal helpers ──────────────────────────────────────────────────────

    async def _open_driver(self, connection_id: str, cfg: ConnectionConfig) -> None:
        """
        Instantiate and connect a driver for `cfg`.
        Only `modbus_tcp` is fully supported; other protocols log a warning
        and are skipped until their drivers are implemented.
        """
        if cfg.protocol != "modbus_tcp":
            log.warning(
                "driver_manager.protocol_not_supported",
                connection_id=connection_id,
                protocol=cfg.protocol,
                note=f"Only modbus_tcp is implemented. Skipping '{cfg.name}'.",
            )
            return

        driver = ModbusDriver(
            host=cfg.host,
            port=cfg.port,
            timeout_ms=cfg.timeout_ms,
            unit_id=cfg.unit_id,
        )
        try:
            await driver.connect()
            self._drivers[connection_id] = driver
            self._keys[connection_id] = _DriverKey.from_config(cfg)
            log.info(
                "driver_manager.driver_connected",
                connection_id=connection_id,
                name=cfg.name,
                host=cfg.host,
                port=cfg.port,
            )
        except ConnectionError as exc:
            log.warning(
                "driver_manager.connect_failed",
                connection_id=connection_id,
                name=cfg.name,
                host=cfg.host,
                error=str(exc),
                note="Driver will be retried on next config reconcile or poll.",
            )
            # Store the driver even if initially disconnected — pymodbus
            # will auto-reconnect on the next read attempt
            self._drivers[connection_id] = driver
            self._keys[connection_id] = _DriverKey.from_config(cfg)

    async def _close_driver(self, connection_id: str) -> None:
        driver = self._drivers.pop(connection_id, None)
        self._keys.pop(connection_id, None)
        if driver is not None:
            try:
                await driver.disconnect()
            except Exception as exc:
                log.warning(
                    "driver_manager.disconnect_error",
                    connection_id=connection_id,
                    error=str(exc),
                )

    # ── Status ────────────────────────────────────────────────────────────────

    @property
    def active_count(self) -> int:
        return len(self._drivers)

    @property
    def connected_count(self) -> int:
        return sum(1 for d in self._drivers.values() if d.is_connected)

    def status_summary(self) -> list[dict]:
        """Return a list of {connection_id, is_connected} for heartbeat/logging."""
        return [
            {"connection_id": cid, "is_connected": d.is_connected}
            for cid, d in self._drivers.items()
        ]
