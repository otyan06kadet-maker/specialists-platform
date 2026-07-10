from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.deps import DbSession, RequireAdmin, get_current_admin
from app.admin.schemas import AdModerationIn, AdvertisementOut
from app.models import AdStatus, Advertisement, User
from app.services.audit import log_action

router = APIRouter(prefix="/admin/ads", tags=["admin:ads"], dependencies=[RequireAdmin])


@router.get("", response_model=list[AdvertisementOut])
async def list_ads(
    session: AsyncSession = DbSession,
    status_filter: AdStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[Advertisement]:
    query = select(Advertisement).order_by(Advertisement.created_at.desc()).limit(limit).offset(offset)
    if status_filter is not None:
        query = query.where(Advertisement.status == status_filter)

    result = await session.execute(query)
    return list(result.scalars().all())


@router.post("/{ad_id}/moderate", response_model=AdvertisementOut)
async def moderate_ad(
    ad_id: uuid.UUID,
    payload: AdModerationIn,
    session: AsyncSession = DbSession,
    admin: User = Depends(get_current_admin),
) -> Advertisement:
    """Раздел 7, 10 ТЗ: реклама публикуется только после согласования с администратором."""
    ad = await session.get(Advertisement, ad_id)
    if ad is None:
        raise HTTPException(status_code=404, detail="Advertisement not found")

    ad.status = AdStatus.APPROVED if payload.approve else AdStatus.REJECTED
    ad.approved_by_admin_id = admin.id
    await session.commit()

    await log_action(
        session, f"advertisement.{'approved' if payload.approve else 'rejected'}",
        actor_user_id=admin.id, entity_type="advertisement", entity_id=ad.id,
    )
    return ad
