"""
Metadata Templates — CRUD endpoints.

Manages template definitions and their fields.
Soft-delete with optional async value wipe across all bound devices.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..database import AsyncSessionLocal, get_db
from ..models import Device, DeviceAppliedTemplate, MetadataTemplate, MetadataTemplateField
from ..schemas import (
    DeleteTemplateBody,
    MetadataTemplateCreate,
    MetadataTemplateFieldCreate,
    MetadataTemplateFieldResponse,
    MetadataTemplateFieldUpdate,
    MetadataTemplateResponse,
    MetadataTemplateUpdate,
)

router = APIRouter(prefix="/metadata-templates", tags=["metadata-templates"])


# ── Helpers ───────────────────────────────────────────────────────────────────

def _template_load_options():
    return (selectinload(MetadataTemplate.fields),)


async def _get_template_or_404(template_id: uuid.UUID, db: AsyncSession) -> MetadataTemplate:
    result = await db.execute(
        select(MetadataTemplate)
        .where(MetadataTemplate.id == template_id)
        .options(*_template_load_options())
    )
    template = result.scalar_one_or_none()
    if template is None:
        raise HTTPException(status_code=404, detail="Metadata template not found")
    return template


async def _get_field_or_404(
    template_id: uuid.UUID, field_id: uuid.UUID, db: AsyncSession
) -> MetadataTemplateField:
    result = await db.execute(
        select(MetadataTemplateField).where(
            MetadataTemplateField.id == field_id,
            MetadataTemplateField.template_id == template_id,
        )
    )
    field = result.scalar_one_or_none()
    if field is None:
        raise HTTPException(status_code=404, detail="Field not found on this template")
    return field


async def _wipe_template_values(template_id: uuid.UUID, field_keys: list[str]) -> None:
    """Background task: remove field keys from devices.metadata for all bound devices."""
    async with AsyncSessionLocal() as db:
        try:
            dat_result = await db.execute(
                select(DeviceAppliedTemplate.device_id).where(
                    DeviceAppliedTemplate.template_id == template_id
                )
            )
            device_ids = dat_result.scalars().all()

            for device_id in device_ids:
                dev_result = await db.execute(
                    select(Device).where(Device.id == device_id)
                )
                device = dev_result.scalar_one_or_none()
                if device:
                    meta = dict(device.metadata_ or {})
                    for key in field_keys:
                        meta.pop(key, None)
                    device.metadata_ = meta

            await db.commit()
        except Exception:
            await db.rollback()
            raise


# ── Template CRUD ─────────────────────────────────────────────────────────────

@router.get("", response_model=list[MetadataTemplateResponse])
async def list_metadata_templates(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(MetadataTemplate)
        .where(MetadataTemplate.deleted_at == None)  # noqa: E711
        .options(*_template_load_options())
        .order_by(MetadataTemplate.created_at)
    )
    return result.scalars().all()


@router.post("", response_model=MetadataTemplateResponse, status_code=status.HTTP_201_CREATED)
async def create_metadata_template(
    body: MetadataTemplateCreate, db: AsyncSession = Depends(get_db)
):
    template = MetadataTemplate(
        name=body.name,
        description=body.description,
        is_global=body.is_global,
        is_system=False,
    )
    db.add(template)
    await db.flush()
    return await _get_template_or_404(template.id, db)


@router.get("/{template_id}", response_model=MetadataTemplateResponse)
async def get_metadata_template(
    template_id: uuid.UUID, db: AsyncSession = Depends(get_db)
):
    return await _get_template_or_404(template_id, db)


@router.patch("/{template_id}", response_model=MetadataTemplateResponse)
async def update_metadata_template(
    template_id: uuid.UUID,
    body: MetadataTemplateUpdate,
    db: AsyncSession = Depends(get_db),
):
    template = await _get_template_or_404(template_id, db)
    if template.is_system:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="System templates cannot be renamed or have their description changed",
        )
    updates = body.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(template, field, value)
    await db.flush()
    return await _get_template_or_404(template_id, db)


@router.delete("/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_metadata_template(
    template_id: uuid.UUID,
    body: DeleteTemplateBody,
    db: AsyncSession = Depends(get_db),
):
    template = await _get_template_or_404(template_id, db)
    if template.is_system:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="System templates cannot be deleted",
        )
    if template.deleted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Template is already deleted",
        )

    template.deleted_at = datetime.now(timezone.utc)
    await db.flush()

    if body.wipe_values:
        field_keys = [f.key for f in template.fields]
        asyncio.create_task(
            _wipe_template_values(template_id, field_keys),
            name=f"wipe-template-{template_id}",
        )


@router.post("/{template_id}/restore", response_model=MetadataTemplateResponse)
async def restore_metadata_template(
    template_id: uuid.UUID, db: AsyncSession = Depends(get_db)
):
    template = await _get_template_or_404(template_id, db)
    if template.deleted_at is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Template is not deleted",
        )
    template.deleted_at = None
    await db.flush()
    return await _get_template_or_404(template_id, db)


# ── Field CRUD ────────────────────────────────────────────────────────────────

@router.post(
    "/{template_id}/fields",
    response_model=MetadataTemplateFieldResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_template_field(
    template_id: uuid.UUID,
    body: MetadataTemplateFieldCreate,
    db: AsyncSession = Depends(get_db),
):
    template = await _get_template_or_404(template_id, db)
    if template.deleted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot add fields to a deleted template",
        )
    field = MetadataTemplateField(
        template_id=template_id,
        key=body.key,
        label=body.label,
        data_type=body.data_type,
        unit=body.unit,
        is_mandatory_hint=body.is_mandatory_hint,
        display_order=body.display_order,
        group_label=body.group_label,
    )
    db.add(field)
    await db.flush()
    await db.refresh(field)
    return field


@router.patch(
    "/{template_id}/fields/{field_id}",
    response_model=MetadataTemplateFieldResponse,
)
async def update_template_field(
    template_id: uuid.UUID,
    field_id: uuid.UUID,
    body: MetadataTemplateFieldUpdate,
    db: AsyncSession = Depends(get_db),
):
    field = await _get_field_or_404(template_id, field_id, db)
    updates = body.model_dump(exclude_unset=True)
    for attr, value in updates.items():
        setattr(field, attr, value)
    await db.flush()
    await db.refresh(field)
    return field


@router.delete("/{template_id}/fields/{field_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_template_field(
    template_id: uuid.UUID,
    field_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    field = await _get_field_or_404(template_id, field_id, db)
    await db.delete(field)
    await db.flush()
