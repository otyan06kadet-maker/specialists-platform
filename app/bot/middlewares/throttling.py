"""
Защита от флуда (раздел 9 ТЗ): не более одного сообщения в THROTTLE_WINDOW секунд
от одного пользователя. Дополняет дневной лимит из app/services/rate_limit.py,
который считает действия по суткам, а не по секундам.

In-memory реализация подходит для одного процесса бота. При горизонтальном
масштабировании (несколько инстансов бота) стоит вынести счётчик в Redis
(например, через `INCR`+`EXPIRE` по ключу `throttle:{telegram_id}`).
"""
from __future__ import annotations

import time
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import Message, TelegramObject

THROTTLE_WINDOW_SECONDS = 0.7


class ThrottlingMiddleware(BaseMiddleware):
    def __init__(self) -> None:
        self._last_seen: dict[int, float] = {}

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        if isinstance(event, Message) and event.from_user is not None:
            user_id = event.from_user.id
            now = time.monotonic()
            last = self._last_seen.get(user_id, 0.0)

            if now - last < THROTTLE_WINDOW_SECONDS:
                # Тихо игнорируем слишком частые сообщения, не отвечаем ничего —
                # это снижает эффективность флуд-атак (нет обратной связи атакующему).
                return None

            self._last_seen[user_id] = now

        return await handler(event, data)
