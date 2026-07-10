from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.deps import DbSession, RequireAdmin
from app.admin.schemas import StatsOut
from app.models import (
    Complaint,
    ComplaintStatus,
    Payment,
    PaymentStatus,
    RequestStatus,
    ServiceRequest,
    SpecialistProfile,
    User,
    VerificationStatus,
)

router = APIRouter(prefix="/admin/stats", tags=["admin:stats"], dependencies=[RequireAdmin])


@router.get("", response_model=StatsOut)
async def get_stats(session: AsyncSession = DbSession) -> StatsOut:
    total_users = (await session.execute(select(func.count(User.id)))).scalar_one()
    blocked_users = (
        await session.execute(select(func.count(User.id)).where(User.is_blocked.is_(True)))
    ).scalar_one()

    total_specialists = (await session.execute(select(func.count(SpecialistProfile.id)))).scalar_one()
    verified_specialists = (
        await session.execute(
            select(func.count(SpecialistProfile.id)).where(
                SpecialistProfile.verification_status == VerificationStatus.VERIFIED
            )
        )
    ).scalar_one()

    requests_on_moderation = (
        await session.execute(
            select(func.count(ServiceRequest.id)).where(ServiceRequest.status == RequestStatus.ON_MODERATION)
        )
    ).scalar_one()
    requests_published = (
        await session.execute(
            select(func.count(ServiceRequest.id)).where(ServiceRequest.status == RequestStatus.PUBLISHED)
        )
    ).scalar_one()

    complaints_new = (
        await session.execute(select(func.count(Complaint.id)).where(Complaint.status == ComplaintStatus.NEW))
    ).scalar_one()

    payments_succeeded_total = (
        await session.execute(
            select(func.coalesce(func.sum(Payment.amount), 0)).where(Payment.status == PaymentStatus.SUCCEEDED)
        )
    ).scalar_one()

    return StatsOut(
        total_users=total_users,
        total_specialists=total_specialists,
        verified_specialists=verified_specialists,
        requests_on_moderation=requests_on_moderation,
        requests_published=requests_published,
        complaints_new=complaints_new,
        payments_succeeded_total=float(payments_succeeded_total),
        blocked_users=blocked_users,
    )
