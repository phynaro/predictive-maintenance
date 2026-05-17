"""Sites — CRUD endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..models import EdgeStatus, Site
from ..schemas import EdgeStatusResponse, SiteCreate, SiteDetailResponse, SiteResponse
from ..services.edge_status_store import get_edge_status_store

router = APIRouter(prefix="/sites", tags=["sites"])


@router.post("", response_model=SiteDetailResponse, status_code=status.HTTP_201_CREATED)
async def create_site(body: SiteCreate, db: AsyncSession = Depends(get_db)):
    """
    Create a site. edge_id is the MQTT client ID for that site's edge gateway.
    """
    site = Site(
        name=body.name,
        timezone=body.timezone,
        location=body.address,
        edge_id=body.edge_id,
    )
    db.add(site)
    await db.flush()
    await db.refresh(site)
    return site


@router.get("", response_model=list[SiteResponse])
async def list_sites(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Site).order_by(Site.created_at))
    return result.scalars().all()


@router.get("/{site_id}", response_model=SiteDetailResponse)
async def get_site(site_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Site).where(Site.id == site_id))
    site = result.scalar_one_or_none()
    if not site:
        raise HTTPException(status_code=404, detail="Site not found")
    return site


@router.delete("/{site_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_site(site_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Site).where(Site.id == site_id))
    site = result.scalar_one_or_none()
    if not site:
        raise HTTPException(status_code=404, detail="Site not found")
    await db.delete(site)


@router.get(
    "/{site_id}/edge-status",
    response_model=EdgeStatusResponse,
    summary="Get live edge health status for a site",
)
async def get_edge_status(
    site_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> EdgeStatusResponse:
    result = await db.execute(select(Site).where(Site.id == site_id))
    site = result.scalar_one_or_none()
    if not site:
        raise HTTPException(status_code=404, detail="Site not found")

    edge_id = site.edge_id

    # Prefer the in-memory store (updated live from MQTT)
    snap = get_edge_status_store().get(edge_id)
    if snap is not None:
        from ..schemas import PlcConnectionStatus
        return EdgeStatusResponse(
            edge_id=edge_id,
            status=snap.status,
            last_seen_at=datetime.fromtimestamp(snap.last_seen_at, tz=timezone.utc),
            is_stale=snap.is_stale,
            applied_config_version=snap.applied_config_version,
            active_devices=snap.active_devices,
            connected_plcs=snap.connected_plcs,
            plc_statuses=[
                PlcConnectionStatus(**s) for s in snap.plc_statuses
            ],
        )

    # Cold-start fallback: read from DB
    db_result = await db.execute(
        select(EdgeStatus).where(EdgeStatus.edge_id == edge_id)
    )
    row = db_result.scalar_one_or_none()
    if row is None:
        return EdgeStatusResponse(
            edge_id=edge_id,
            status="unknown",
            last_seen_at=None,
            is_stale=True,
            applied_config_version=None,
            active_devices=None,
            connected_plcs=None,
        )

    last_seen = row.last_seen_at
    is_stale = (
        (datetime.now(timezone.utc) - last_seen).total_seconds() > 90
        if last_seen else True
    )
    return EdgeStatusResponse(
        edge_id=edge_id,
        status=row.status,
        last_seen_at=last_seen,
        is_stale=is_stale,
        applied_config_version=row.applied_config_version,
        active_devices=None,
        connected_plcs=None,
    )
