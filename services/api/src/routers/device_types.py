"""Device types and parameter templates — read-only reference data."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..database import get_db
from ..models import DeviceType, DeviceTypeParameter, ParameterTemplate
from ..schemas import DeviceTypeResponse, ParameterTemplateResponse

router = APIRouter(tags=["reference"])


@router.get("/device-types", response_model=list[DeviceTypeResponse])
async def list_device_types(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(DeviceType).order_by(DeviceType.name))
    return result.scalars().all()


@router.get("/device-types/{device_type_id}/parameters", response_model=list[ParameterTemplateResponse])
async def list_device_type_parameters(
    device_type_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """List the parameter templates assigned to a device type."""
    result = await db.execute(
        select(ParameterTemplate)
        .join(DeviceTypeParameter, DeviceTypeParameter.parameter_template_id == ParameterTemplate.id)
        .where(DeviceTypeParameter.device_type_id == device_type_id)
        .order_by(ParameterTemplate.tier, ParameterTemplate.logical_name)
    )
    return result.scalars().all()


@router.get("/parameter-templates", response_model=list[ParameterTemplateResponse])
async def list_parameter_templates(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(ParameterTemplate).order_by(ParameterTemplate.tier, ParameterTemplate.logical_name)
    )
    return result.scalars().all()
