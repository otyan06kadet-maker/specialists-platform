"""
Аутентификация для HTML-интерфейса админки (app/admin/ui.py) — через cookie,
в отличие от Bearer JWT для API (app/admin/deps.py). Тот же JWT-токен и тот
же decode_access_token, просто источник токена другой (cookie вместо header),
потому что браузер не удобно заставлять слать Authorization-заголовок при
обычной навигации по ссылкам.

Плюс CSRF-защита (double-submit cookie): при логине ставится второй,
НЕ-httponly cookie `csrf_token` со случайным значением. Каждая форма в
шаблонах кладёт это же значение в скрытое поле; при POST сверяем поле формы
с cookie — раз атакующий с другого сайта не может прочитать чужие cookie
(браузерная политика same-origin), подделать совпадающее значение он не
может, даже если заставит жертву отправить POST на наш домен.
`SameSite=Lax` на admin_token уже блокирует межсайтовый POST с этим cookie,
но double-submit токен — независимый второй рубеж (на случай будущих
послаблений SameSite/прокси и т.п.), стандартная практика для админ-панелей.
"""
from __future__ import annotations

import secrets
import uuid

from fastapi import Depends, Form, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.deps import get_db
from app.models import User, UserRole
from app.services.auth import TokenError, decode_access_token

COOKIE_NAME = "admin_token"
CSRF_COOKIE_NAME = "csrf_token"


def generate_csrf_token() -> str:
    return secrets.token_urlsafe(32)


class NotAuthenticatedUI(Exception):
    """Поднимается, когда в UI-запросе нет валидного cookie-токена админа.
    Обрабатывается в app/admin/main.py редиректом на страницу логина, а не
    голым 401 — это HTML-интерфейс для людей, а не JSON API."""


class InvalidCSRFToken(Exception):
    """Поднимается при несовпадении csrf_token из формы и из cookie."""


async def require_admin_ui(request: Request, session: AsyncSession = Depends(get_db)) -> User:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise NotAuthenticatedUI()

    try:
        payload = decode_access_token(token)
        user_id = uuid.UUID(payload.get("sub", ""))
    except (TokenError, ValueError):
        raise NotAuthenticatedUI()

    user = await session.get(User, user_id)
    if user is None or user.role != UserRole.ADMIN or user.is_blocked:
        raise NotAuthenticatedUI()

    return user


async def verify_csrf(request: Request, csrf_token: str = Form(...)) -> None:
    """Зависимость для всех POST-хендлеров UI: сверяет поле формы с cookie."""
    cookie_value = request.cookies.get(CSRF_COOKIE_NAME)
    if not cookie_value or not secrets.compare_digest(cookie_value, csrf_token):
        raise InvalidCSRFToken()
