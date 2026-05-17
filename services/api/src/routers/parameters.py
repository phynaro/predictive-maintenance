"""Device parameters — tag mapping and custom parameter management."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..database import get_db
from ..models import Device, DeviceParameter
from ..mqtt_client import MQTTClient, get_mqtt_client
from ..schemas import (
    CustomParameterCreate,
    DeviceParameterResponse,
    ParameterTagUpdate,
)
from ..services.config_publisher import increment_device_config_version, push_site_config
from ..services.parameter_validation import (
    apply_parameter_updates,
    build_custom_parameter_fields,
    ensure_unique_logical_name,
)

router = APIRouter(prefix="/devices/{device_id}/parameters", tags=["parameters"])


async def _get_param_or_404(
    device_id: uuid.UUID,
    param_id: uuid.UUID,
    db: AsyncSession,
) -> DeviceParameter:
    result = await db.execute(
        select(DeviceParameter)
        .where(
            DeviceParameter.id == param_id,
            DeviceParameter.device_id == device_id,
        )
        .options(selectinload(DeviceParameter.template))
    )
    param = result.scalar_one_or_none()
    if not param:
        raise HTTPException(status_code=404, detail="Parameter not found")
    return param


async def _get_device_site(device_id: uuid.UUID, db: AsyncSession) -> uuid.UUID:
    result = await db.execute(
        select(Device.site_id).where(Device.id == device_id)
    )
    site_id = result.scalar_one_or_none()
    if site_id is None:
        raise HTTPException(status_code=404, detail="Device not found")
    return site_id


@router.get("", response_model=list[DeviceParameterResponse])
async def list_parameters(
    device_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(DeviceParameter)
        .where(DeviceParameter.device_id == device_id)
        .options(selectinload(DeviceParameter.template))
        .order_by(DeviceParameter.tier, DeviceParameter.custom_logical_name)
    )
    return result.scalars().all()


@router.patch("/{param_id}", response_model=DeviceParameterResponse)
async def update_parameter(
    device_id: uuid.UUID,
    param_id: uuid.UUID,
    body: ParameterTagUpdate,
    db: AsyncSession = Depends(get_db),
    mqtt: MQTTClient = Depends(get_mqtt_client),
):
    param = await _get_param_or_404(device_id, param_id, db)
    site_id = await _get_device_site(device_id, db)

    updates = body.model_dump(exclude_none=True)
    if not updates:
        return param

    if not any(getattr(param, k) != v for k, v in updates.items()):
        return param

    apply_parameter_updates(param, updates)

    await increment_device_config_version(device_id, db)
    await db.flush()
    await db.refresh(param)
    try:
        await push_site_config(site_id, db, mqtt)
    except ValueError:
        pass

    return param


@router.post(
    "",
    response_model=DeviceParameterResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_custom_parameter(
    device_id: uuid.UUID,
    body: CustomParameterCreate,
    db: AsyncSession = Depends(get_db),
    mqtt: MQTTClient = Depends(get_mqtt_client),
):
    site_id = await _get_device_site(device_id, db)

    await ensure_unique_logical_name(device_id, body.logical_name, db)

    fields = build_custom_parameter_fields(body)
    param = DeviceParameter(device_id=device_id, parameter_template_id=None, **fields)
    apply_parameter_updates(param, {})

    db.add(param)

    await increment_device_config_version(device_id, db)
    await db.flush()
    await db.refresh(param)

    try:
        await push_site_config(site_id, db, mqtt)
    except ValueError:
        pass

    return param


@router.delete("/{param_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_parameter(
    device_id: uuid.UUID,
    param_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    mqtt: MQTTClient = Depends(get_mqtt_client),
):
    param = await _get_param_or_404(device_id, param_id, db)
    site_id = await _get_device_site(device_id, db)

    if param.tier == "custom":
        await db.delete(param)
    else:
        param.is_active = False

    await increment_device_config_version(device_id, db)
    await db.flush()

    try:
        await push_site_config(site_id, db, mqtt)
    except ValueError:
        pass
