"""
Config Publisher
----------------
Builds the full device configuration payload for a site and publishes it
as a retained MQTT message to {edge_id}/config.

Payload shape (v2):
{
    "config_version": <int>,
    "site_id": "<uuid>",
    "connections": [          ← one entry per active PlcConnection at the site
        {
            "id":          "<uuid>",
            "name":        "Main Panel PLC-01",
            "protocol":    "modbus_tcp",
            "host":        "192.168.1.100",
            "port":        502,
            "unit_id":     1,
            "timeout_ms":  3000,
            "retry_count": 3
        },
        ...
    ],
    "devices": [
        {
            "id":                    "<uuid>",
            "name":                  "Pump-01",
            "connection_id":         "<plc_connection uuid | null>",
            "poll_interval_seconds": 10,
            "is_active":             true,
            "parameters": [...]
        },
        ...
    ]
}

The edge DriverManager uses `connections[]` to open one driver per PLC and
routes each device's polls to the driver identified by `connection_id`.
"""

from __future__ import annotations

import uuid

import structlog
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..models import Device, DeviceParameter, PlcConnection, Site
from ..mqtt_client import MQTTClient

log = structlog.get_logger(__name__)


async def push_site_config(
    site_id: uuid.UUID,
    db: AsyncSession,
    mqtt: MQTTClient,
) -> dict:
    """
    Build the full config payload (v2) for a site and publish it to the site's edge.

    Returns a summary dict with edge_id, config_version, connection_count,
    device_count, param_count.
    Raises ValueError if the site is missing or inactive.
    """

    # ── Fetch site ────────────────────────────────────────────────────────────
    site_row = await db.execute(
        select(Site).where(Site.id == site_id, Site.is_active == True)
    )
    site: Site | None = site_row.scalar_one_or_none()
    if site is None:
        raise ValueError(f"No active site found for {site_id}")

    # ── Fetch active PLC connections for this site ────────────────────────────
    conn_result = await db.execute(
        select(PlcConnection)
        .where(PlcConnection.site_id == site_id, PlcConnection.is_active == True)
        .order_by(PlcConnection.created_at)
    )
    connections: list[PlcConnection] = list(conn_result.scalars().all())

    connection_payloads = [
        {
            "id":          str(c.id),
            "name":        c.name,
            "protocol":    c.protocol,
            "host":        str(c.host),
            "port":        c.port,
            "unit_id":     c.unit_id,
            "timeout_ms":  c.timeout_ms,
            "retry_count": c.retry_count,
        }
        for c in connections
    ]

    # ── Fetch devices with their parameters ───────────────────────────────────
    devices_result = await db.execute(
        select(Device)
        .where(Device.site_id == site_id)
        .options(selectinload(Device.parameters).selectinload(DeviceParameter.template))
        .order_by(Device.created_at)
    )
    devices: list[Device] = list(devices_result.scalars().all())

    config_version = max((d.config_version for d in devices), default=0)

    device_payloads = []
    total_params = 0

    for device in devices:
        pollable_params = [
            p for p in device.parameters
            if not p.is_derived
            and not p.is_static
            and p.plc_tag_path
            and p.is_active
        ]

        device_payloads.append({
            "id":                    str(device.id),
            "name":                  device.name,
            "connection_id":         str(device.plc_connection_id) if device.plc_connection_id else None,
            "poll_interval_seconds": device.poll_interval_seconds,
            "is_active":             device.is_active,
            "parameters": [
                {
                    "id":             str(p.id),
                    "logical_name":   p.logical_name,
                    "display_name":   p.display_name,
                    "plc_tag_path":   p.plc_tag_path,
                    "unit":           p.unit or "",
                    "scaling_factor": float(p.scaling_factor),
                    "offset_value":   float(p.offset_value),
                    "is_ml_feature":  p.is_ml_feature,
                    "log_to_influx":  p.log_to_influx,
                }
                for p in pollable_params
            ],
        })
        total_params += len(pollable_params)

    config_payload = {
        "config_version": config_version,
        "site_id":        str(site_id),
        "connections":    connection_payloads,
        "devices":        device_payloads,
    }

    published = mqtt.publish_config(site.edge_id, config_payload)
    if not published:
        log.warning(
            "config_publisher.publish_failed",
            edge_id=site.edge_id,
            config_version=config_version,
        )
        raise RuntimeError(
            "MQTT broker is not connected; config was not published. "
            "Check GET /api/v1/health (mqtt should be connected)."
        )

    log.info(
        "config_publisher.pushed",
        edge_id=site.edge_id,
        config_version=config_version,
        connection_count=len(connection_payloads),
        device_count=len(device_payloads),
        param_count=total_params,
    )

    return {
        "edge_id":          site.edge_id,
        "config_version":   config_version,
        "connection_count": len(connection_payloads),
        "device_count":     len(device_payloads),
        "param_count":      total_params,
        "published":        True,
    }


async def increment_device_config_version(
    device_id: uuid.UUID,
    db: AsyncSession,
) -> int:
    """
    Bump config_version for a device to (site max + 1).

    Published MQTT config uses max(device.config_version) for the site. If we only
    incremented the edited device, a new pump at version 3 would be ignored while
    another device sits at 34 — the edge would never pick up tag mapping changes.
    """
    site_row = await db.execute(
        select(Device.site_id).where(Device.id == device_id)
    )
    site_id = site_row.scalar_one_or_none()
    if site_id is None:
        raise ValueError(f"Device not found: {device_id}")

    max_row = await db.execute(
        select(func.coalesce(func.max(Device.config_version), 0)).where(
            Device.site_id == site_id
        )
    )
    new_version = int(max_row.scalar_one()) + 1

    result = await db.execute(
        update(Device)
        .where(Device.id == device_id)
        .values(config_version=new_version)
        .returning(Device.config_version)
    )
    await db.flush()
    return int(result.scalar_one())
