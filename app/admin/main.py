"""
Backend админ-панели (раздел 8 ТЗ).

Запуск (для разработки):
    uvicorn app.admin.main:app --reload --port 8001

Все эндпоинты защищены Bearer-токеном (см. app/admin/deps.py).
Swagger-документация доступна на /docs после запуска.
"""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import PlainTextResponse

from app.admin.routers import ads, auth, categories, complaints, payments, requests, specialists, stats, users
from app.admin.ui import not_authenticated_handler, router as ui_router
from app.admin.ui_auth import InvalidCSRFToken, NotAuthenticatedUI

app = FastAPI(
    title="Specialists Platform — Admin API",
    description="Административный API: модерация, пользователи, специалисты, платежи, реклама, статистика.",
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

app.include_router(ui_router)
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(specialists.router)
app.include_router(requests.router)
app.include_router(complaints.router)
app.include_router(payments.router)
app.include_router(categories.router)
app.include_router(ads.router)
app.include_router(stats.router)


@app.get("/health", tags=["health"])
async def health_check() -> dict[str, str]:
    return {"status": "ok"}
