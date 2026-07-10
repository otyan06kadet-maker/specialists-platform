"""
Middleware проверяет Telegram ID на входе в любой хендлер (раздел 9 ТЗ):
заблокированные пользователи не должны иметь возможность взаимодействовать с ботом.
"""
from __future__ import annotations

from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Update

from app.db.session import async_session_factory
from app.services.security import is_telegram_user_blocked


class BlockListMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = data.get("event_from_user")
        if user is not None:
            async with async_session_factory() as session:
                if await is_telegram_user_blocked(session, user.id):
                    # Тихо игнорируем — не даём заблокированному понять,
                    # что бот вообще что-то замечает.
                    return None
        return await handler(event, data)
