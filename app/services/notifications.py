"""
Отправка уведомлений пользователю в Telegram из процессов, которые не держат
aiogram Bot (админ-API, вебхуки) — напрямую через Bot API HTTP-эндпоинт.
Так админка может уведомить пользователя о решении по заявке/анкете, не деля
процесс с самим ботом.
"""
from __future__ import annotations

import logging

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


async def notify_user(telegram_id: int, text: str) -> bool:
    """Возвращает True при успешной отправке. Ошибки логируются, но не бросаются —
    сбой уведомления не должен ломать основной запрос (например, модерацию в админке)."""
    if not settings.bot_token:
        logger.warning("BOT_TOKEN не задан — уведомление пользователю %s не отправлено", telegram_id)
        return False

    url = f"https://api.telegram.org/bot{settings.bot_token}/sendMessage"

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(url, json={"chat_id": telegram_id, "text": text, "parse_mode": "HTML"})
            resp.raise_for_status()
        return True
    except httpx.HTTPError as exc:
        logger.warning("Не удалось отправить уведомление пользователю %s: %s", telegram_id, exc)
        return False
