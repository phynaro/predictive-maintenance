"""
Devices — CRUD endpoints.

Every mutation that affects what the edge polls triggers a config push.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..constants import CUSTOM_DEVICE_TYPE_ID
from ..database import get_db
from ..models import Device, DeviceParameter, DeviceTypeParameter, ParameterTemplate, PlcConnection
from ..mqtt_client import MQTTClient, get_mqtt_client
from ..schemas import (
    ConfigPushResponse,
    DeviceCreate,
    DeviceDetailResponse,
    DeviceResponse,
    DeviceUpdate,
)
from ..services.config_publisher import increment_device_config_version, push_site_config

router = APIRouter(prefix="/devices", tags=["devices"])


def _build_metadata(base: dict[str, Any] | None, rated_current: float | None) -> dict[str, Any]:
    meta = dict(base or {})
    if rated_current is not None:
        meta["rated_current_a"] = rated_current
    return meta


def _device_load_options():
    """Eager loads required for DeviceResponse / DeviceDetailResponse serializers."""
    return (
        selectinload(Device.plc_connection),
        selectinload(Device.parameters).selectinload(DeviceParameter.template),
    )


async def _validate_plc_connection_for_site(
    plc_connection_id: uuid.UUID | None,
    site_id: uuid.UUID,
    db: AsyncSession,
) -> None:
    if plc_connection_id is None:
        return

    result = await db.execute(
        select(PlcConnection).where(PlcConnection.id == plc_connection_id)
    )
    conn = result.scalar_one_or_none()
    if conn is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="PLC connection not found",
        )
    if conn.site_id != site_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="PLC connection belongs to a different site",
        )


async def _get_device_or_404(device_id: uuid.UUID, db: AsyncSession) -> Device:
    result = await db.execute(
        select(Device)
        .where(Device.id == device_id)
        .options(*_device_load_options())
    )
    device = result.scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")
    return device


async def _seed_parameters(device: Device, db: AsyncSession) -> None:
    """Copy device_type_parameters into device_parameters (PLC tags mapped later)."""
    if device.device_type_id is None:
        return

    dtp_result = await db.execute(
        select(DeviceTypeParameter)
        .where(DeviceTypeParameter.device_type_id == device.device_type_id)
        .options(selectinload(DeviceTypeParameter.template))
    )
    dtps = dtp_result.scalars().all()
    if not dtps:
        return

    for dtp in dtps:
        t: ParameterTemplate = dtp.template
        param = DeviceParameter(
            device_id=device.id,
            parameter_template_id=t.id,
            custom_logical_name=None,
            display_name=t.display_name,
            unit=t.default_unit,
            scaling_factor=1.0,
            offset_value=0.0,
            tier=dtp.tier_override or t.tier,
            is_ml_feature=t.is_ml_feature,
            is_derived=t.is_derived,
            is_active=True,
            plc_tag_path=None,
        )
        db.add(param)


@router.post("", response_model=DeviceDetailResponse, status_code=status.HTTP_201_CREATED)
async def create_device(
    body: DeviceCreate,
    db: AsyncSession = Depends(get_db),
    mqtt: MQTTClient = Depends(get_mqtt_client),
):
    await _validate_plc_connection_for_site(body.plc_connection_id, body.site_id, db)

    device_type_id = body.device_type_id or CUSTOM_DEVICE_TYPE_ID

    device = Device(
        site_id=body.site_id,
        device_type_id=device_type_id,
        plc_connection_id=body.plc_connection_id,
        name=body.name,
        description=body.description,
        location_in_plant=body.location,
        poll_interval_seconds=body.poll_interval_seconds,
        metadata_=_build_metadata(body.metadata, body.rated_current),
        config_version=1,
    )
    db.add(device)
    await db.flush()

    await _seed_parameters(device, db)
    await db.flush()

    try:
        await push_site_config(body.site_id, db, mqtt)
    except ValueError:
        pass

    return await _get_device_or_404(device.id, db)


@router.get("", response_model=list[DeviceResponse])
async def list_devices(
    site_id: uuid.UUID | None = None,
    db: AsyncSession = Depends(get_db),
):
    q = select(Device).options(*_device_load_options()).order_by(Device.created_at)
    if site_id:
        q = q.where(Device.site_id == site_id)
    result = await db.execute(q)
    return result.scalars().all()


@router.get("/{device_id}", response_model=DeviceDetailResponse)
async def get_device(device_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    return await _get_device_or_404(device_id, db)


@router.patch("/{device_id}", response_model=DeviceDetailResponse)
async def update_device(
    device_id: uuid.UUID,
    body: DeviceUpdate,
    db: AsyncSession = Depends(get_db),
    mqtt: MQTTClient = Depends(get_mqtt_client),
):
    device = await _get_device_or_404(device_id, db)

    changed = False
    updates = body.model_dump(exclude_unset=True)

    if "plc_connection_id" in updates:
        await _validate_plc_connection_for_site(
            updates["plc_connection_id"], device.site_id, db
        )

    if "location" in updates:
        device.location_in_plant = updates.pop("location")
        changed = True

    if "rated_current" in updates:
        rated = updates.pop("rated_current")
        meta = dict(device.metadata_ or {})
        if rated is None:
            meta.pop("rated_current_a", None)
        else:
            meta["rated_current_a"] = rated
        device.metadata_ = meta
        changed = True

    if "metadata" in updates:
        meta = dict(device.metadata_ or {})
        meta.update(updates.pop("metadata"))
        device.metadata_ = meta
        changed = True

    for field, value in updates.items():
        if getattr(device, field) != value:
            setattr(device, field, value)
            changed = True

    if changed:
        await increment_device_config_version(device_id, db)
        await db.flush()
        try:
            await push_site_config(device.site_id, db, mqtt)
        except ValueError:
            pass

    return await _get_device_or_404(device_id, db)


@router.delete("/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_device(
    device_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    mqtt: MQTTClient = Depends(get_mqtt_client),
):
    device = await _get_device_or_404(device_id, db)
    site_id = device.site_id

    device.is_active = False
    await increment_device_config_version(device_id, db)
    await db.flush()

    try:
        await push_site_config(site_id, db, mqtt)
    except ValueError:
        pass


@router.post("/{device_id}/push-config", response_model=ConfigPushResponse)
async def manual_push_config(
    device_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    mqtt: MQTTClient = Depends(get_mqtt_client),
):
    device = await _get_device_or_404(device_id, db)
    try:
        await increment_device_config_version(device_id, db)
        await db.flush()
        result = await push_site_config(device.site_id, db, mqtt)
        return ConfigPushResponse(**result)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
