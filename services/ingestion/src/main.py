"""
Ingestion Service — Entry Point
---------------------------------
Startup sequence:
  1. Load settings from environment
  2. Configure structlog
  3. Start InfluxDB writer
  4. Start MQTT handler  (subscribes to +/readings and +/readings/replay)
  5. Run until SIGINT / SIGTERM

The MQTT handler:
  - Writes live readings directly to InfluxDB  (no ACK)
  - Writes replay batches to InfluxDB, then publishes ACK to {edge_id}/ack
"""

from __future__ import annotations

import asyncio
import logging
import signal
import sys

import structlog

from .influx_writer import InfluxWriter
from .mqtt_handler import MQTTHandler
from .settings import get_settings


# ── Logging ───────────────────────────────────────────────────────────────────

def configure_logging(level: str = "INFO") -> None:
    numeric = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(
        level   = numeric,
        stream  = sys.stdout,
        format  = "%(message)s",
    )
    structlog.configure(
        processors=[
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class = structlog.make_filtering_bound_logger(numeric),
        logger_factory= structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


log = structlog.get_logger(__name__)


# ── Main ──────────────────────────────────────────────────────────────────────

async def run() -> None:
    settings = get_settings()
    configure_logging()

    log.info(
        "ingestion.starting",
        broker = f"{settings.mqtt_broker_host}:{settings.mqtt_broker_port}",
        influx = settings.influxdb_url,
        bucket = settings.influxdb_bucket,
    )

    writer  = InfluxWriter(settings)
    handler = MQTTHandler(settings, writer)

    await writer.start()
    await handler.start()

    log.info("ingestion.running", subscribed=["+/readings", "+/readings/replay"])

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()

    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop_event.set)

    await stop_event.wait()

    log.info("ingestion.shutting_down")
    await handler.stop()
    await writer.stop()
    log.info("ingestion.stopped")


def main() -> None:
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
