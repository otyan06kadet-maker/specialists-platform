from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.deps import DbSession, RequireAdmin, get_current_admin
from app.admin.schemas import SpecialistModerationIn, SpecialistOut
from app.models import SpecialistProfile, User, VerificationStatus
from app.services.audit import log_action
from app.services.notifications import notify_user

router = APIRouter(prefix="/admin/specialists", tags=["admin:specialists"], dependencies=[RequireAdmin])


@router.get("", response_model=list[SpecialistOut])
async def list_specialists(
    session: AsyncSession = DbSession,
    verification_status: VerificationStatus | None = Query(default=None),
    city: str | None = Query(default=None),
    limit: int = Query(default=50, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[SpecialistProfile]:
    query = select(SpecialistProfile).order_by(SpecialistProfile.created_at.desc()).limit(limit).offset(offset)
    if verification_status is not None:
        query = query.where(SpecialistProfile.verification_status == verification_status)
    if city is not None:
        query = query.where(SpecialistProfile.city == city)

    result = await session.execute(query)
    return list(result.scalars().all())


@router.get("/pending", response_model=list[SpecialistOut])
async def list_pending_specialists(session: AsyncSession = DbSession) -> list[SpecialistProfile]:
    result = await session.execute(
        select(SpecialistProfile)
        .where(SpecialistProfile.verification_status == VerificationStatus.PENDING)
        .order_by(SpecialistProfile.created_at.asc())
    )
    return list(result.scalars().all())


@router.post("/{specialist_id}/moderate", response_model=SpecialistOut)
async def moderate_specialist(
    specialist_id: uuid.UUID,
    payload: SpecialistModerationIn,
    session: AsyncSession = DbSession,
    admin: User = Depends(get_current_admin),
) -> SpecialistProfile:
    if payload.decision not in (VerificationStatus.VERIFIED, VerificationStatus.REJECTED):
        raise HTTPException(status_code=400, detail="decision must be VERIFIED or REJECTED")

    profile = await session.get(SpecialistProfile, specialist_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="Specialist profile not found")

    profile.verification_status = payload.decision
    await session.commit()

    await log_action(
        session,
        f"specialist.{payload.decision.value}",
        actor_user_id=admin.id,
        entity_type="specialist_profile",
        entity_id=profile.id,
        metadata={"notes": payload.notes},
    )

    owner = await session.get(User, profile.user_id)
    if owner is not None:
        if payload.decision == VerificationStatus.VERIFIED:
            text = "✅ Ваша анкета прошла проверку и опубликована! Доступны заявки клиентов: /requests"
        else:
            text = "❌ Ваша анкета отклонена администратором."
            if payload.notes:
                text += f"\nПричина: {payload.notes}"
        await notify_user(owner.telegram_id, text)

    return profile
