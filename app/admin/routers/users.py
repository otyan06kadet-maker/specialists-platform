from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.deps import DbSession, RequireAdmin, get_current_admin
from app.admin.schemas import BlockUserIn, UserOut
from app.models import BlockTargetType, User
from app.services.audit import log_action
from app.services.security import block_value, is_telegram_user_blocked, is_value_blocked

router = APIRouter(prefix="/admin/users", tags=["admin:users"], dependencies=[RequireAdmin])


@router.get("", response_model=list[UserOut])
async def list_users(
    session: AsyncSession = DbSession,
    is_blocked: bool | None = Query(default=None),
    limit: int = Query(default=50, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[User]:
    query = select(User).order_by(User.created_at.desc()).limit(limit).offset(offset)
    if is_blocked is not None:
        query = query.where(User.is_blocked == is_blocked)

    result = await session.execute(query)
    return list(result.scalars().all())


@router.get("/{user_id}", response_model=UserOut)
async def get_user(user_id: uuid.UUID, session: AsyncSession = DbSession) -> User:
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.post("/{user_id}/block", response_model=UserOut)
async def block_user(
    user_id: uuid.UUID,
    payload: BlockUserIn,
    session: AsyncSession = DbSession,
    admin: User = Depends(get_current_admin),
) -> User:
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    user.is_blocked = True
    user.blocked_reason = payload.reason
    user.blocked_at = datetime.now(timezone.utc)
    await session.commit()

    # блокируем и по Telegram ID для мгновенного эффекта в боте (раздел 9 ТЗ)
    if not await is_telegram_user_blocked(session, user.telegram_id):
        await block_value(session, BlockTargetType.TELEGRAM_ID, str(user.telegram_id), payload.reason)
    if user.phone and not await is_value_blocked(session, BlockTargetType.PHONE, user.phone):
        await block_value(session, BlockTargetType.PHONE, user.phone, payload.reason)

    await log_action(
        session, "user.blocked", actor_user_id=admin.id, entity_type="user", entity_id=user.id,
        metadata={"reason": payload.reason},
    )
    return user


@router.post("/{user_id}/unblock", response_model=UserOut)
async def unblock_user(
    user_id: uuid.UUID, session: AsyncSession = DbSession, admin: User = Depends(get_current_admin)
) -> User:
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    user.is_blocked = False
    user.blocked_reason = None
    user.blocked_at = None
    await session.commit()

    await log_action(session, "user.unblocked", actor_user_id=admin.id, entity_type="user", entity_id=user.id)
    return user
