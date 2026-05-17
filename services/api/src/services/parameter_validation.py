"""Validation and normalization for device parameters."""

from __future__ import annotations

import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..models import DeviceParameter


async def ensure_unique_logical_name(
    device_id: uuid.UUID,
    logical_name: str,
    db: AsyncSession,
    exclude_param_id: uuid.UUID | None = None,
) -> None:
    result = await db.execute(
        select(DeviceParameter)
        .where(DeviceParameter.device_id == device_id)
        .options(selectinload(DeviceParameter.template))
    )
    for p in result.scalars().all():
        if exclude_param_id and p.id == exclude_param_id:
            continue
        if p.logical_name == logical_name:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Parameter logical name '{logical_name}' already exists on this device",
            )


def apply_parameter_updates(param: DeviceParameter, updates: dict) -> None:
    """
    Apply PATCH/create fields and enforce static / derived / template rules.
    Mutates param in place.
    """
    if param.is_derived:
        forbidden = {"is_static", "static_value", "plc_tag_path", "log_to_influx"}
        if forbidden.intersection(updates):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Derived parameters cannot change kind or PLC mapping",
            )

    if param.parameter_template_id is not None and updates.get("is_static") is True:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Template-backed parameters cannot be converted to static",
        )

    for field, value in updates.items():
        setattr(param, field, value)

    # Static normalization
    if param.is_static:
        param.plc_tag_path = None
        param.log_to_influx = False
        if param.static_value is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="static_value is required for static parameters",
            )
    else:
        param.static_value = None

    if param.is_derived:
        param.plc_tag_path = None
        param.is_static = False
        param.static_value = None

    if (
        param.is_active
        and not param.is_derived
        and not param.is_static
        and not param.plc_tag_path
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Active time-series parameters require a PLC tag path",
        )

def build_custom_parameter_fields(body) -> dict:
    """Map CustomParameterCreate to DeviceParameter constructor kwargs."""
    is_static = body.is_static
    has_plc_tag = bool(body.plc_tag_path)
    return {
        "custom_logical_name": body.logical_name,
        "display_name": body.display_name,
        "plc_tag_path": None if is_static else body.plc_tag_path,
        "unit": body.unit,
        "scaling_factor": body.scaling_factor,
        "offset_value": body.offset_value,
        "alert_min": body.alert_min,
        "alert_max": body.alert_max,
        "tier": "custom",
        "is_ml_feature": body.is_ml_feature,
        "is_derived": False,
        "is_static": is_static,
        "static_value": body.static_value if is_static else None,
        "log_to_influx": False if is_static else body.log_to_influx,
        "is_active": is_static or has_plc_tag,
    }
