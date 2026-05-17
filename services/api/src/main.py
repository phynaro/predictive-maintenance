"""
Predictive Maintenance — API Service
--------------------------------------
FastAPI application with lifespan-managed resources:
  - PostgreSQL async engine (SQLAlchemy)
  - MQTT client (config push + WebSocket feed)

All routes are prefixed with /api/v1.
WebSocket endpoint is at /ws/readings/{site_id}.
"""

from __future__ import annotations

import asyncio as _asyncio
import logging
import sys
from contextlib import asynccontextmanager
from typing import AsyncGenerator

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .database import engine
from .mqtt_client import init_mqtt_client, shutdown_mqtt_client
from .routers import device_types, devices, metadata_templates, parameters, plc_connections, readings, sites, ws
from .settings import get_settings


# ── Logging ───────────────────────────────────────────────────────────────────

def configure_logging(level: str = "INFO") -> None:
    numeric = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(level=numeric, stream=sys.stdout, format="%(message)s")
    structlog.configure(
        processors=[
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(numeric),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


log = structlog.get_logger(__name__)


# ── Lifespan ──────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """
    Startup:  connect to MQTT broker.
    Shutdown: close MQTT + DB engine.
    PostgreSQL pool is created lazily by SQLAlchemy on first query.
    """
    settings = get_settings()
    configure_logging(settings.log_level)

    log.info(
        "api.starting",
        mqtt   = f"{settings.mqtt_broker_host}:{settings.mqtt_broker_port}",
        influx = settings.influxdb_url,
    )

    # Connect MQTT (config push + WS feed)
    mqtt = await init_mqtt_client(settings)
    if not mqtt.is_connected:
        log.error(
            "api.mqtt_not_connected",
            broker=f"{settings.mqtt_broker_host}:{settings.mqtt_broker_port}",
            hint="Check MQTT_USERNAME is not set to edge credentials in shared .env",
        )
    log.info("api.mqtt_ready", connected=mqtt.is_connected)

    # Start TTL cleanup for connection test store (runs every 30 s)
    from .services.test_store import get_test_store

    async def _cleanup_loop() -> None:
        store = get_test_store()
        while True:
            await _asyncio.sleep(30)
            removed = store.purge_expired()
            if removed:
                log.debug("test_store.purged", count=removed)

    cleanup_task = _asyncio.create_task(_cleanup_loop(), name="test-store-cleanup")

    yield   # ← app is running

    # Graceful shutdown
    log.info("api.shutting_down")
    cleanup_task.cancel()
    try:
        await cleanup_task
    except _asyncio.CancelledError:
        pass
    await shutdown_mqtt_client()
    await engine.dispose()
    log.info("api.stopped")


# ── Application ───────────────────────────────────────────────────────────────

settings = get_settings()

app = FastAPI(
    title       = "Predictive Maintenance API",
    version     = "1.0.0",
    description = "Edge-to-cloud predictive maintenance platform",
    lifespan    = lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins     = settings.cors_origins,
    allow_credentials = True,
    allow_methods     = ["*"],
    allow_headers     = ["*"],
)

# ── Routers ───────────────────────────────────────────────────────────────────

API = "/api/v1"

app.include_router(sites.router,            prefix=API)
app.include_router(plc_connections.router,  prefix=API)
app.include_router(devices.router,          prefix=API)
app.include_router(parameters.router,       prefix=API)
app.include_router(readings.router,         prefix=API)
app.include_router(device_types.router,     prefix=API)
app.include_router(metadata_templates.router, prefix=API)
app.include_router(ws.router)               # WebSocket has its own /ws prefix


# ── Health check ──────────────────────────────────────────────────────────────

@app.get("/api/v1/health", tags=["health"])
async def health():
    from .mqtt_client import get_mqtt_client
    mqtt = get_mqtt_client()
    return {
        "status": "ok",
        "mqtt":   "connected" if mqtt.is_connected else "disconnected",
    }
