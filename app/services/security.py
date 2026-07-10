"""Проверка блокировок по Telegram ID, телефону или IP (раздел 9 ТЗ)."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import BlockListEntry, BlockTargetType


async def is_value_blocked(session: AsyncSession, target_type: BlockTargetType, value: str) -> bool:
    result = await session.execute(
        select(BlockListEntry).where(
            BlockListEntry.target_type == target_type,
            BlockListEntry.value == value,
        )
    )
    return result.scalar_one_or_none() is not None


async def is_telegram_user_blocked(session: AsyncSession, telegram_id: int) -> bool:
    return await is_value_blocked(session, BlockTargetType.TELEGRAM_ID, str(telegram_id))


async def block_value(
    session: AsyncSession, target_type: BlockTargetType, value: str, reason: str | None, admin_id=None
) -> None:
    entry = BlockListEntry(
        target_type=target_type, value=value, reason=reason, created_by_admin_id=admin_id
    )
    session.add(entry)
    await session.commit()
