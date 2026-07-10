from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.deps import DbSession, RequireAdmin, get_current_admin
from app.admin.schemas import ComplaintOut, ComplaintResolutionIn
from app.models import Complaint, ComplaintStatus, User
from app.services.audit import log_action

router = APIRouter(prefix="/admin/complaints", tags=["admin:complaints"], dependencies=[RequireAdmin])


@router.get("", response_model=list[ComplaintOut])
async def list_complaints(
    session: AsyncSession = DbSession,
    status_filter: ComplaintStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[Complaint]:
    query = select(Complaint).order_by(Complaint.created_at.desc()).limit(limit).offset(offset)
    if status_filter is not None:
        query = query.where(Complaint.status == status_filter)

    result = await session.execute(query)
    return list(result.scalars().all())


@router.post("/{complaint_id}/resolve", response_model=ComplaintOut)
async def resolve_complaint(
    complaint_id: uuid.UUID,
    payload: ComplaintResolutionIn,
    session: AsyncSession = DbSession,
    admin: User = Depends(get_current_admin),
) -> Complaint:
    if payload.status not in (ComplaintStatus.RESOLVED, ComplaintStatus.DISMISSED):
        raise HTTPException(status_code=400, detail="status must be RESOLVED or DISMISSED")

    complaint = await session.get(Complaint, complaint_id)
    if complaint is None:
        raise HTTPException(status_code=404, detail="Complaint not found")

    complaint.status = payload.status
    complaint.resolution_notes = payload.resolution_notes
    complaint.resolved_at = datetime.now(timezone.utc)
    complaint.resolved_by_admin_id = admin.id
    await session.commit()

    await log_action(
        session, f"complaint.{payload.status.value}", actor_user_id=admin.id,
        entity_type="complaint", entity_id=complaint.id,
    )
    return complaint
