"""
Telegram-бот (aiogram). Может запускаться:
- отдельным процессом: `python -m app.bot.main` (для VPS/docker-compose,
  где сервисы разнесены);
- как фоновая задача внутри app.combined_main (упрощённый вариант для
  деплоя на Railway/Render одним сервисом — см. docs/DEPLOYMENT.md).
"""
from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.redis import RedisStorage

from app.bot.handlers import (
    browse_requests,
    payments,
    profile,
    registration,
    requests,
    search_specialists,
    specialist,
)
from app.bot.middlewares.blocklist import BlockListMiddleware
from app.bot.middlewares.throttling import ThrottlingMiddleware
from app.config import settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


def create_bot_and_dispatcher() -> tuple[Bot, Dispatcher]:
    if not settings.bot_token:
        raise RuntimeError(
            "BOT_TOKEN не задан. Укажите его в .env (см. .env.example) перед запуском бота."
        )

    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    # RedisStorage вместо дефолтного MemoryStorage: черновики заявок/анкет и
    # прогресс регистрации переживают перезапуск/деплой бота. Без этого весь
    # FSM-стейт (в т.ч. незавершённая регистрация) терялся бы при рестарте.
    storage = RedisStorage.from_url(settings.redis_url)
    dp = Dispatcher(storage=storage)

    # Middleware безопасности — проверяется до любого хендлера
    dp.update.outer_middleware(ThrottlingMiddleware())
    dp.update.outer_middleware(BlockListMiddleware())

    # Роутеры сценариев
    dp.include_router(registration.router)
    dp.include_router(requests.router)
    dp.include_router(specialist.router)
    dp.include_router(browse_requests.router)
    dp.include_router(payments.router)
    dp.include_router(profile.router)
    dp.include_router(search_specialists.router)

    return bot, dp


async def run_bot() -> None:
    """Запускает polling. Не возвращается, пока бот работает — вызывающий
    код должен обернуть это в asyncio.create_task(), если нужно продолжать
    делать что-то ещё (см. app/combined_main.py)."""
    bot, dp = create_bot_and_dispatcher()
    logger.info("Бот запускается...")
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


async def main() -> None:
    await run_bot()


if __name__ == "__main__":
    asyncio.run(main())
