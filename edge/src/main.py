"""
Edge Collector — Main Entry Point
----------------------------------
Startup sequence:
  1. Load config.yaml + env-var secrets  (Pydantic Settings)
  2. Configure structlog
  3. Open SQLite buffer  (offline readings + config cache)
  4. Connect MQTT publisher  (starts replay worker automatically on connect)
  5. Create DriverManager  (opens PLC drivers lazily on first config push)
  6. Start polling scheduler
  7. Start config sync service  (subscribes to {edge_id}/config retained topic)
  8. Wait for initial config  (from SQLite cache or MQTT, up to 30 s)
  9. Publish online status heartbeat
  10. Run heartbeat loop until SIGINT / SIGTERM

Graceful shutdown:
  - Cancel polling tasks
  - Close all PLC drivers  (via DriverManager)
  - Publish offline status
  - Disconnect MQTT
  - Close SQLite buffer

PLC connections are no longer configured in config.yaml.
They are delivered dynamically via the MQTT config payload (v2) and managed
by the DriverManager.  The edge will start without any PLC connection open;
drivers are opened automatically when the first config arrives from the cloud.
"""

from __future__ import annotations

import asyncio
import logging
import logging.handlers
import signal
import sys
import time
from pathlib import Path

import structlog

from .buffer.sqlite_buffer import SQLiteBuffer
from .collector.driver_manager import DriverManager
from .collector.scheduler import PollingScheduler
from .config.settings import load_settings
from .mqtt.config_sync import ConfigSyncService
from .mqtt.publisher import MQTTPublisher


# ── Logging ───────────────────────────────────────────────────────────────────

def configure_logging(
    level: str,
    log_file: str,
    max_bytes: int,
    backup_count: int,
) -> None:
    numeric_level = getattr(logging, level.upper(), logging.INFO)

    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stdout)]

    log_path = Path(log_file)
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(
            logging.handlers.RotatingFileHandler(
                log_file,
                maxBytes=max_bytes,
                backupCount=backup_count,
                encoding="utf-8",
            )
        )
    except OSError:
        pass  # Dev environment without /app/data is fine

    logging.basicConfig(level=numeric_level, handlers=handlers, format="%(message)s")

    is_debug = level.upper() == "DEBUG"
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.dev.ConsoleRenderer()
            if is_debug
            else structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


log = structlog.get_logger(__name__)


# ── Heartbeat ─────────────────────────────────────────────────────────────────

async def heartbeat_loop(
    publisher: MQTTPublisher,
    scheduler: PollingScheduler,
    driver_manager: DriverManager,
    interval: int = 30,
) -> None:
    """Publish a retained status message every `interval` seconds."""
    while True:
        await asyncio.sleep(interval)
        buffered = await publisher.buffered_count()
        await publisher.publish_status(
            "online",
            extra={
                "active_devices":    scheduler.active_device_count,
                "active_plcs":       driver_manager.active_count,
                "connected_plcs":    driver_manager.connected_count,
                "plc_status":        driver_manager.status_summary(),
                "buffered_rows":     buffered,
                "ts":                int(time.time() * 1000),
            },
        )
        if buffered > 0:
            log.info(
                "heartbeat.sent",
                buffered=buffered,
                active_plcs=driver_manager.active_count,
                connected_plcs=driver_manager.connected_count,
            )


# ── Main ──────────────────────────────────────────────────────────────────────

async def run() -> None:

    # 1. Settings
    settings = load_settings()
    lg = settings.logging

    # 2. Logging
    configure_logging(
        level        = lg.level,
        log_file     = lg.file,
        max_bytes    = lg.max_bytes,
        backup_count = lg.backup_count,
    )
    structlog.contextvars.bind_contextvars(
        edge_id   = settings.edge.id,
        site_name = settings.edge.site_name,
    )
    log.info("edge.starting", edge_id=settings.edge.id, site=settings.edge.site_name)

    # 3. SQLite buffer
    buffer = SQLiteBuffer(
        db_path  = settings.buffer.db_path,
        max_rows = settings.buffer.max_rows,
    )
    await buffer.open()
    log.info("buffer.opened", path=settings.buffer.db_path)

    # 4. MQTT publisher  (replay worker starts automatically after connect)
    publisher = MQTTPublisher(
        settings = settings.mqtt,
        edge_id  = settings.edge.id,
        buffer   = buffer,
    )
    await publisher.connect()

    # 5. Driver Manager  (PLC drivers opened lazily when config arrives)
    driver_manager = DriverManager()
    log.info(
        "driver_manager.created",
        note="PLC connections will be opened when the first config push arrives.",
    )

    # 6. Polling scheduler
    scheduler = PollingScheduler(
        driver_manager = driver_manager,
        publisher      = publisher,
    )
    await scheduler.start()

    # 7. Config sync  (passes scheduler.on_config_change as callback)
    config_sync = ConfigSyncService(
        settings         = settings.mqtt,
        edge_id          = settings.edge.id,
        buffer           = buffer,
        on_config_change = scheduler.on_config_change,
    )
    await config_sync.start()

    # 8. Wait for initial config
    log.info("config_sync.waiting")
    got_config = await config_sync.wait_for_config(timeout=30.0)
    if not got_config:
        log.warning(
            "config_sync.no_config",
            note="No config in cache and no MQTT response within 30 s. "
                 "Polling will start automatically when cloud pushes config.",
        )

    # 9. Online status
    await publisher.publish_status(
        "online",
        extra={
            "config_version":  config_sync.current_version,
            "active_devices":  scheduler.active_device_count,
            "active_plcs":     driver_manager.active_count,
            "connected_plcs":  driver_manager.connected_count,
            "plc_status":      driver_manager.status_summary(),
        },
    )
    log.info(
        "edge.running",
        active_devices   = scheduler.active_device_count,
        active_plcs      = driver_manager.active_count,
        connected_plcs   = driver_manager.connected_count,
        config_version   = config_sync.current_version,
        buffered_rows    = await publisher.buffered_count(),
    )

    # 10. Run until signal
    stop_event = asyncio.Event()

    def _signal_handler() -> None:
        log.info("edge.shutdown_signal")
        stop_event.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, _signal_handler)

    hb_task = asyncio.create_task(
        heartbeat_loop(publisher, scheduler, driver_manager, interval=30),
        name="heartbeat",
    )

    await stop_event.wait()

    # Graceful shutdown
    log.info("edge.shutting_down")

    hb_task.cancel()
    try:
        await hb_task
    except asyncio.CancelledError:
        pass

    await scheduler.stop()
    await config_sync.stop()
    await driver_manager.close_all()          # close all PLC connections
    await publisher.publish_status("offline")
    await publisher.disconnect()
    await buffer.close()

    log.info("edge.stopped")


def main() -> None:
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
