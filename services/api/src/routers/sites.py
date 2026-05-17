"""Sites — CRUD endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..models import Site
from ..schemas import SiteCreate, SiteDetailResponse, SiteResponse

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
