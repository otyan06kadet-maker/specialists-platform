"""
Упрощённый вариант деплоя: бот, админ-панель (API + веб-интерфейс) и
вебхуки — всё в ОДНОМ процессе на одном порту. Сделано специально для
деплоя на Railway/Render/аналоги, где проще всего поднять один веб-сервис,
а не разбираться с несколькими сервисами и docker-compose.

Запуск:
    uvicorn app.combined_main:app --host 0.0.0.0 --port $PORT

Если вам не подходит "всё в одном" (например, отдельный VPS с
docker-compose, где сервисы стоит разносить для масштабирования) —
используйте вместо этого app/bot/main.py, app/admin/main.py,
app/webhooks/main.py по отдельности, как описано в docs/DEPLOYMENT.md.

Бот запускается как фоновая asyncio-задача при старте веб-сервера. Если
BOT_TOKEN не задан, бот просто не стартует (с предупреждением в логах) —
админка и вебхуки при этом продолжают работать, это не считается фатальной
ошибкой всего процесса.
"""
from __future__ import annotations

import asyncio
import logging

from fastapi import FastAPI
from fastapi.responses import PlainTextResponse

from app.admin.routers import ads, auth, categories, complaints, payments, requests, specialists, stats, users
from app.admin.ui import not_authenticated_handler, router as admin_ui_router
from app.admin.ui_auth import InvalidCSRFToken, NotAuthenticatedUI
from app.bot.main import run_bot
from app.config import settings
from app.webhooks.routes import router as webhooks_router

logger = logging.getLogger(__name__)

app = FastAPI(
    title="Specialists Platform",
    description="Бот + админ-панель + вебхуки в одном процессе (упрощённый деплой).",
    version="0.1.0",
)

app.add_exception_handler(NotAuthenticatedUI, not_authenticated_handler)


async def _invalid_csrf_handler(request, exc) -> PlainTextResponse:
    return PlainTextResponse(
        "Форма устарела или сессия истекла (проверка CSRF не пройдена). "
        "Обновите страницу и попробуйте снова.",
        status_code=403,
    )


app.add_exception_handler(InvalidCSRFToken, _invalid_csrf_handler)

app.include_router(admin_ui_router)
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(specialists.router)
app.include_router(requests.router)
app.include_router(complaints.router)
app.include_router(payments.router)
app.include_router(categories.router)
app.include_router(ads.router)
app.include_router(stats.router)
app.include_router(webhooks_router)

_bot_task: asyncio.Task | None = None


@app.on_event("startup")
async def _start_bot_in_background() -> None:
    global _bot_task
    if not settings.bot_token:
        logger.warning(
            "BOT_TOKEN не задан — бот НЕ запущен, работает только админка/вебхуки. "
            "Задайте BOT_TOKEN в переменных окружения, чтобы включить бота."
        )
        return

    _bot_task = asyncio.create_task(run_bot())
    logger.info("Бот запущен фоновой задачей внутри combined_main.")


@app.on_event("shutdown")
async def _stop_bot() -> None:
    if _bot_task is not None:
        _bot_task.cancel()
