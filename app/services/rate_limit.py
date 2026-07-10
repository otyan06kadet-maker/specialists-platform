"""
Лимиты (раздел 4, 9 ТЗ): не более 3 заявок в сутки от одного пользователя,
плюс общий механизм для лимита сообщений/других действий.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import RateLimitCounter


def _today_window_start() -> datetime:
    now = datetime.now(timezone.utc)
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


async def check_and_increment(
    session: AsyncSession, key: str, scope_id: str, limit: int
) -> tuple[bool, int]:
    """
    Атомарно увеличивает счётчик для (key, scope_id, текущее окно=сутки) через
    `INSERT ... ON CONFLICT DO UPDATE` (upsert в одном запросе — без гонки между
    select и insert при параллельных запросах от одного пользователя) и
    возвращает (allowed, current_count_after_increment).

    Если после увеличения счётчик превысил limit — считаем действие отклонённым,
    но счётчик уже увеличен (это осознанный компромисс: проще и безопаснее, чем
    "прочитать-проверить-записать", которое было бы неатомарным). Небольшой
    перерасход лимита на 1 при гонке не критичен для данного сценария.
    """
    window_start = _today_window_start()

    stmt = (
        pg_insert(RateLimitCounter)
        .values(key=key, scope_id=scope_id, window_start=window_start, count=1)
        .on_conflict_do_update(
            index_elements=["key", "scope_id", "window_start"],
            set_={"count": RateLimitCounter.count + 1},
        )
        .returning(RateLimitCounter.count)
    )
    result = await session.execute(stmt)
    new_count = result.scalar_one()
    await session.commit()

    return new_count <= limit, new_count


async def check_daily_request_limit(session: AsyncSession, user_id: str) -> tuple[bool, int]:
    """Специализированная обёртка под лимит заявок в сутки (по умолчанию 3)."""
    return await check_and_increment(
        session, key="requests_per_day", scope_id=str(user_id), limit=settings.max_requests_per_day
    )


async def check_messages_limit(session: AsyncSession, telegram_id: int, limit: int = 20) -> tuple[bool, int]:
    """Общий лимит сообщений/действий в сутки — защита от флуда (раздел 9 ТЗ)."""
    return await check_and_increment(
        session, key="messages_per_day", scope_id=str(telegram_id), limit=limit
    )
