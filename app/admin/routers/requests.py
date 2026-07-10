from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.deps import DbSession, RequireAdmin, get_current_admin
from app.admin.schemas import RequestModerationIn, ServiceRequestOut
from app.models import ModerationDecision, RequestStatus, ServiceRequest, User
from app.services.audit import log_action
from app.services.notifications import notify_user

router = APIRouter(prefix="/admin/requests", tags=["admin:requests"], dependencies=[RequireAdmin])


@router.get("", response_model=list[ServiceRequestOut])
async def list_requests(
    session: AsyncSession = DbSession,
    status_filter: RequestStatus | None = Query(default=None, alias="status"),
    city: str | None = Query(default=None),
    limit: int = Query(default=50, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[ServiceRequest]:
    query = select(ServiceRequest).order_by(ServiceRequest.created_at.desc()).limit(limit).offset(offset)
    if status_filter is not None:
        query = query.where(ServiceRequest.status == status_filter)
    if city is not None:
        query = query.where(ServiceRequest.city == city)

    result = await session.execute(query)
    return list(result.scalars().all())


@router.get("/on_moderation", response_model=list[ServiceRequestOut])
async def list_on_moderation(session: AsyncSession = DbSession) -> list[ServiceRequest]:
    result = await session.execute(
        select(ServiceRequest)
        .where(ServiceRequest.status == RequestStatus.ON_MODERATION)
        .order_by(ServiceRequest.created_at.asc())
    )
    return list(result.scalars().all())


@router.post("/{request_id}/moderate", response_model=ServiceRequestOut)
async def moderate_request(
    request_id: uuid.UUID,
    payload: RequestModerationIn,
    session: AsyncSession = DbSession,
    admin: User = Depends(get_current_admin),
) -> ServiceRequest:
    service_request = await session.get(ServiceRequest, request_id)
    if service_request is None:
        raise HTTPException(status_code=404, detail="Request not found")

    if payload.approve:
        service_request.status = RequestStatus.PUBLISHED
        service_request.moderation_decision = ModerationDecision.MANUAL_APPROVED
    else:
        service_request.status = RequestStatus.REJECTED
        service_request.moderation_decision = ModerationDecision.MANUAL_REJECTED

    service_request.moderation_notes = payload.notes
    await session.commit()

    await log_action(
        session,
        f"request.{'approved' if payload.approve else 'rejected'}",
        actor_user_id=admin.id,
        entity_type="service_request",
        entity_id=service_request.id,
        metadata={"notes": payload.notes},
    )

    author = await session.get(User, service_request.author_id)
    if author is not None:
        if payload.approve:
            text = "✅ Ваша заявка прошла проверку и опубликована для специалистов!"
        else:
            text = "❌ Ваша заявка отклонена администратором."
            if payload.notes:
                text += f"\nПричина: {payload.notes}"
        await notify_user(author.telegram_id, text)

    return service_request


@router.delete("/{request_id}")
async def delete_request(
    request_id: uuid.UUID, session: AsyncSession = DbSession, admin: User = Depends(get_current_admin)
) -> dict[str, bool]:
    """Раздел 10 ТЗ: администрация вправе удалить заявку без объяснения причин."""
    service_request = await session.get(ServiceRequest, request_id)
    if service_request is None:
        raise HTTPException(status_code=404, detail="Request not found")

    await session.delete(service_request)
    await session.commit()
    await log_action(
        session, "request.deleted_by_admin", actor_user_id=admin.id,
        entity_type="service_request", entity_id=request_id,
    )
    return {"deleted": True}
