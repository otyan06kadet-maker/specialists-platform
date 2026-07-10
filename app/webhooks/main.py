"""
Отдельный сервис вебхуков (для варианта деплоя, где сервисы разнесены —
VPS/docker-compose). Для упрощённого однопроцессного деплоя (Railway/Render)
см. app/combined_main.py, который подключает тот же router.

Запуск (для разработки):
    uvicorn app.webhooks.main:app --reload --port 8002

Эти URL нужно указать в личных кабинетах провайдеров:
    {PAYMENTS_WEBHOOK_BASE_URL}/stripe
    {PAYMENTS_WEBHOOK_BASE_URL}/przelewy24
    {PAYMENTS_WEBHOOK_BASE_URL}/payu
    {PAYMENTS_WEBHOOK_BASE_URL}/fondy

PUBLIC_BASE_URL в .env должен указывать на этот же сервис (или его публичный
домен) — иначе ссылка подтверждения email, которая формируется как
`{PUBLIC_BASE_URL}/verify-email?token=...`, будет вести в никуда.
"""
from __future__ import annotations

from fastapi import FastAPI

from app.webhooks.routes import router

app = FastAPI(title="Specialists Platform — Payment Webhooks")
app.include_router(router)
