"""
Readings — query sensor time-series data from InfluxDB.

GET /readings/{device_id}
  Returns the last N minutes of readings for all parameters of a device.

GET /readings/{device_id}/{parameter_id}
  Returns a time range of readings for a single parameter.
  Supports downsampled buckets for longer time windows.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query
from influxdb_client import InfluxDBClient
from influxdb_client.client.flux_table import FluxTable

from ..schemas import ParameterReadings, ReadingPoint
from ..settings import get_settings

log = structlog.get_logger(__name__)
router = APIRouter(prefix="/readings", tags=["readings"])


# ── InfluxDB client (per-request, lightweight) ────────────────────────────────

def _get_influx():
    s = get_settings()
    return InfluxDBClient(url=s.influxdb_url, token=s.influxdb_token, org=s.influxdb_org)


def _pick_bucket(minutes: int) -> str:
    """Select the right bucket based on requested time range."""
    s = get_settings()
    if minutes <= 180:           # ≤ 3 h  → raw data
        return s.influxdb_bucket
    if minutes <= 60 * 24 * 7:  # ≤ 7 d  → 1-minute aggregates
        return s.influxdb_bucket_1m
    return s.influxdb_bucket_1h


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _flux_time(dt: datetime) -> str:
    return _to_utc(dt).strftime("%Y-%m-%dT%H:%M:%SZ")


MAX_RANGE_MINUTES = 60 * 24 * 30


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("/{device_id}", response_model=list[ParameterReadings])
async def get_device_readings(
    device_id:   uuid.UUID,
    minutes:     Optional[int] = Query(
        default=None, ge=1, le=MAX_RANGE_MINUTES, description="Relative window in minutes",
    ),
    start:       Optional[datetime] = Query(default=None, description="Range start (ISO 8601)"),
    end:         Optional[datetime] = Query(default=None, description="Range end (ISO 8601)"),
    parameter_id: Optional[uuid.UUID] = Query(default=None, description="Filter to a single parameter"),
):
    """
    Query readings for a device from InfluxDB.
    Use either `minutes` (relative) or both `start` and `end` (absolute range).
    Automatically selects the right bucket (raw / 1m / 1h) based on time span.
    """
    if (start is None) ^ (end is None):
        raise HTTPException(
            status_code=400,
            detail="Provide both start and end for a range query, or use minutes alone",
        )

    if start is not None and end is not None:
        if start >= end:
            raise HTTPException(status_code=400, detail="start must be before end")
        span_minutes = int((end - start).total_seconds() / 60)
        if span_minutes < 1:
            span_minutes = 1
        if span_minutes > MAX_RANGE_MINUTES:
            raise HTTPException(
                status_code=400,
                detail=f"Range exceeds {MAX_RANGE_MINUTES} minutes (30 days)",
            )
        range_clause = (
            f'|> range(start: time(v: "{_flux_time(start)}"), stop: time(v: "{_flux_time(end)}"))'
        )
        bucket_minutes = span_minutes
    else:
        window_minutes = minutes if minutes is not None else 60
        range_clause = f"|> range(start: -{window_minutes}m)"
        bucket_minutes = window_minutes

    s      = get_settings()
    bucket = _pick_bucket(bucket_minutes)

    # Build Flux filter
    param_filter = (
        f'|> filter(fn: (r) => r.parameter_id == "{parameter_id}")'
        if parameter_id
        else ""
    )

    flux = f"""
from(bucket: "{bucket}")
  {range_clause}
  |> filter(fn: (r) => r._measurement == "sensor_readings")
  |> filter(fn: (r) => r.device_id == "{device_id}")
  {param_filter}
  |> filter(fn: (r) => r._field == "value")
  |> sort(columns: ["_time"], desc: false)
"""

    try:
        client = _get_influx()
        tables: list[FluxTable] = client.query_api().query(flux, org=s.influxdb_org)
        client.close()
    except Exception as exc:
        log.error("readings.influx_error", error=str(exc))
        raise HTTPException(status_code=503, detail="InfluxDB query failed")

    # Group rows by parameter_id
    groups: dict[str, dict] = {}
    for table in tables:
        for record in table.records:
            pid = record.values.get("parameter_id", "unknown")
            if pid not in groups:
                groups[pid] = {
                    "device_id":    str(device_id),
                    "parameter_id": pid,
                    "logical_name": record.values.get("logical_name", ""),
                    "unit":         record.values.get("unit"),
                    "points":       [],
                }
            groups[pid]["points"].append(
                ReadingPoint(ts=record.get_time(), value=record.get_value())
            )

    return list(groups.values())


@router.get("/{device_id}/latest", response_model=list[ParameterReadings])
async def get_latest_readings(device_id: uuid.UUID):
    """Return the single most recent reading per parameter for a device."""
    s = get_settings()
    flux = f"""
from(bucket: "{s.influxdb_bucket}")
  |> range(start: -24h)
  |> filter(fn: (r) => r._measurement == "sensor_readings")
  |> filter(fn: (r) => r.device_id == "{device_id}")
  |> filter(fn: (r) => r._field == "value")
  |> last()
"""
    try:
        client = _get_influx()
        tables = client.query_api().query(flux, org=s.influxdb_org)
        client.close()
    except Exception as exc:
        log.error("readings.influx_error", error=str(exc))
        raise HTTPException(status_code=503, detail="InfluxDB query failed")

    groups: dict[str, dict] = {}
    for table in tables:
        for record in table.records:
            pid = record.values.get("parameter_id", "unknown")
            groups[pid] = {
                "device_id":    str(device_id),
                "parameter_id": pid,
                "logical_name": record.values.get("logical_name", ""),
                "unit":         record.values.get("unit"),
                "points":       [ReadingPoint(ts=record.get_time(), value=record.get_value())],
            }

    return list(groups.values())
