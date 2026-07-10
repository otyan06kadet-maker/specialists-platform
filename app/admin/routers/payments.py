from __future__ import annotations

from fastapi import APIRouter, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.deps import DbSession, RequireAdmin
from app.admin.schemas import PaymentOut
from app.models import Payment, PaymentStatus

router = APIRouter(prefix="/admin/payments", tags=["admin:payments"], dependencies=[RequireAdmin])


@router.get("", response_model=list[PaymentOut])
async def list_payments(
    session: AsyncSession = DbSession,
    status_filter: PaymentStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[Payment]:
    query = select(Payment).order_by(Payment.created_at.desc()).limit(limit).offset(offset)
    if status_filter is not None:
        query = query.where(Payment.status == status_filter)

    result = await session.execute(query)
    return list(result.scalars().all())
