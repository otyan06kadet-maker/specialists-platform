"""
Общие фикстуры для тестов. Модели используют postgresql-специфичные типы
(UUID, ARRAY, JSONB), поэтому SQLite для интеграционных тестов не подходит —
нужен реальный Postgres (см. tests/README.md и docker-compose.yml).
"""
from __future__ import annotations

import os

import pytest

# Гарантируем, что тесты не пытаются постучаться в настоящий Telegram/Stripe/etc.
os.environ.setdefault("BOT_TOKEN", "test-token")
os.environ.setdefault("ADMIN_JWT_SECRET", "test-secret")


@pytest.fixture
def anyio_backend():
    return "asyncio"
