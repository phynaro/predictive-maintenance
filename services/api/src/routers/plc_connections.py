"""
PLC Connections — CRUD endpoints.

A PlcConnection represents one physical PLC (or communication endpoint) at a
site.  Multiple devices share the same connection; the edge DriverManager
opens one protocol driver per connection.

Mutations that change host / port / protocol trigger a config push so the
edge DriverManager hot-reloads the affected driver without restarting.

Routes
------
POST   /plc-connections                          create
GET    /plc-connections?site_id=<uuid>           list (site_id required)
GET    /plc-connections/{connection_id}          get
PATCH  /plc-connections/{connection_id}          update
DELETE /plc-connections/{connection_id}          delete (hard delete if no devices)
POST   /plc-connections/{connection_id}/push-config  manual config push
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..models import Device, PlcConnection, Site
from ..mqtt_client import MQTTClient, get_mqtt_client
from ..schemas import (
    ConfigPushResponse,
    ConnectionTestAccepted,
    ConnectionTestResult,
    PlcConnectionCreate,
    PlcConnectionResponse,
    PlcConnectionUpdate,
)
from ..services.config_publisher import push_site_config
from ..services.edge_status_store import get_edge_status_store
from ..services.test_store import get_test_store

router = APIRouter(prefix="/plc-connections", tags=["plc-connections"])


# ── Helpers ───────────────────────────────────────────────────────────────────

async def _get_or_404(conn_id: uuid.UUID, db: AsyncSession) -> PlcConnection:
    result = await db.execute(
        select(PlcConnection).where(PlcConnection.id == conn_id)
    )
    conn = result.scalar_one_or_none()
    if not conn:
        raise HTTPException(status_code=404, detail="PLC connection not found")
    return conn


async def _site_or_404(site_id: uuid.UUID, db: AsyncSession) -> Site:
    result = await db.execute(select(Site).where(Site.id == site_id))
    site = result.scalar_one_or_none()
    if not site:
        raise HTTPException(status_code=404, detail="Site not found")
    return site


async def _push_or_warn(site_id: uuid.UUID, db: AsyncSession, mqtt: MQTTClient) -> None:
    """Best-effort config push — never raises so the mutation still succeeds."""
    try:
        await push_site_config(site_id, db, mqtt)
    except ValueError:
        pass


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.post(
    "",
    response_model=PlcConnectionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a PLC connection",
)
async def create_plc_connection(
    body: PlcConnectionCreate,
    db: AsyncSession = Depends(get_db),
    mqtt: MQTTClient = Depends(get_mqtt_client),
):
    """
    Create a new PLC connection for a site.
    A config push is triggered automatically so the edge opens the new driver.
    """
    await _site_or_404(body.site_id, db)

    conn = PlcConnection(
        site_id=body.site_id,
        name=body.name,
        protocol=body.protocol,
        host=body.host,
        port=body.port,
        unit_id=body.unit_id,
        timeout_ms=body.timeout_ms,
        retry_count=body.retry_count,
    )
    db.add(conn)
    await db.flush()
    await db.refresh(conn)

    await _push_or_warn(body.site_id, db, mqtt)
    return conn


@router.get(
    "",
    response_model=list[PlcConnectionResponse],
    summary="List PLC connections for a site",
)
async def list_plc_connections(
    site_id: uuid.UUID = Query(..., description="Filter by site"),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(PlcConnection)
        .where(PlcConnection.site_id == site_id)
        .order_by(PlcConnection.created_at)
    )
    return result.scalars().all()


@router.get(
    "/{connection_id}",
    response_model=PlcConnectionResponse,
    summary="Get a PLC connection",
)
async def get_plc_connection(
    connection_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    return await _get_or_404(connection_id, db)


@router.patch(
    "/{connection_id}",
    response_model=PlcConnectionResponse,
    summary="Update a PLC connection",
)
async def update_plc_connection(
    connection_id: uuid.UUID,
    body: PlcConnectionUpdate,
    db: AsyncSession = Depends(get_db),
    mqtt: MQTTClient = Depends(get_mqtt_client),
):
    """
    Update host, port, protocol, or other connection settings.
    Triggers a config push so the edge DriverManager hot-reloads the driver.
    """
    conn = await _get_or_404(connection_id, db)

    changed = False
    for field, value in body.model_dump(exclude_none=True).items():
        if getattr(conn, field) != value:
            setattr(conn, field, value)
            changed = True

    if changed:
        await db.flush()
        await db.refresh(conn)
        await _push_or_warn(conn.site_id, db, mqtt)

    return conn


@router.delete(
    "/{connection_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a PLC connection",
)
async def delete_plc_connection(
    connection_id: uuid.UUID,
    force: bool = Query(
        False,
        description="Set true to delete even if devices are still assigned to this connection",
    ),
    db: AsyncSession = Depends(get_db),
    mqtt: MQTTClient = Depends(get_mqtt_client),
):
    """
    Delete a PLC connection.

    If any devices still reference this connection the request will fail with
    409 unless `?force=true` is passed, in which case `plc_connection_id` is
    set to NULL on those devices (they will poll nothing until reassigned).
    """
    conn = await _get_or_404(connection_id, db)

    # Check for devices using this connection
    device_result = await db.execute(
        select(Device).where(Device.plc_connection_id == connection_id)
    )
    linked_devices = device_result.scalars().all()

    if linked_devices and not force:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"{len(linked_devices)} device(s) are still assigned to this connection. "
                "Re-assign them first, or pass ?force=true to detach them automatically."
            ),
        )

    # Detach devices (SET NULL — matches DB ON DELETE SET NULL)
    for device in linked_devices:
        device.plc_connection_id = None

    site_id = conn.site_id
    await db.delete(conn)
    await db.flush()

    await _push_or_warn(site_id, db, mqtt)


@router.post(
    "/{connection_id}/push-config",
    response_model=ConfigPushResponse,
    summary="Manually push site config to edge",
)
async def push_config_for_connection(
    connection_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    mqtt: MQTTClient = Depends(get_mqtt_client),
):
    """
    Force-push the full site config to the edge so the DriverManager
    re-evaluates this connection.  Useful after manual DB edits.
    """
    conn = await _get_or_404(connection_id, db)
    try:
        result = await push_site_config(conn.site_id, db, mqtt)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    return {**result, "message": "Config published to edge"}


@router.post(
    "/{connection_id}/test",
    response_model=ConnectionTestAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Trigger a connection test (ICMP + TCP) at the edge",
)
async def trigger_connection_test(
    connection_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    mqtt: MQTTClient = Depends(get_mqtt_client),
):
    conn = await _get_or_404(connection_id, db)

    # Resolve edge_id via the site
    site_result = await db.execute(
        select(Site).where(Site.id == conn.site_id)
    )
    site = site_result.scalar_one_or_none()
    if not site:
        raise HTTPException(status_code=404, detail="Site not found for this connection")

    edge_status = get_edge_status_store().get(site.edge_id)
    if edge_status is None or edge_status.status != "online" or edge_status.is_stale:
        raise HTTPException(
            status_code=503,
            detail="Edge is offline or unreachable. Cannot run connection test.",
        )

    test_id = get_test_store().create(str(conn.host), conn.port)

    published = mqtt.publish_test_command(
        edge_id    = site.edge_id,
        test_id    = test_id,
        host       = str(conn.host),
        port       = conn.port,
        timeout_ms = conn.timeout_ms,
    )
    if not published:
        raise HTTPException(status_code=503, detail="Failed to publish test command to MQTT broker")

    return ConnectionTestAccepted(test_id=test_id)


@router.get(
    "/{connection_id}/test/{test_id}",
    response_model=ConnectionTestResult,
    summary="Poll for a connection test result",
)
async def get_connection_test_result(
    connection_id: uuid.UUID,
    test_id: str,
    db: AsyncSession = Depends(get_db),
):
    await _get_or_404(connection_id, db)  # validate connection exists

    entry = get_test_store().get(test_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Test not found or expired")

    if entry.is_timed_out:
        return ConnectionTestResult(
            test_id = test_id,
            status  = "timeout",
            error   = "No response from edge within 30 s",
        )

    if entry.is_pending:
        return ConnectionTestResult(test_id=test_id, status="pending")

    r = entry.result
    icmp_ok = r.get("icmp_ok")
    tcp_ok  = r.get("tcp_ok")
    overall_ok = icmp_ok is True and tcp_ok is True
    error = r.get("error") or (
        "incomplete result from edge" if icmp_ok is None or tcp_ok is None else None
    )
    return ConnectionTestResult(
        test_id    = test_id,
        status     = "ok" if overall_ok else "failed",
        icmp_ok    = icmp_ok,
        tcp_ok     = tcp_ok,
        latency_ms = r.get("latency_ms"),
        error      = error,
    )
