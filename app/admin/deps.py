"""
Зависимости для админ-панели.

Аутентификация — JWT, полученный через POST /admin/auth/login (см.
app/admin/routers/auth.py). Токен передаётся как `Authorization: Bearer <jwt>`.
Проверяется подпись, срок действия, роль ADMIN и что аккаунт не заблокирован.
"""
from __future__ import annotations

import uuid
from typing import AsyncGenerator

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import async_session_factory
from app.models import User, UserRole
from app.services.auth import TokenError, decode_access_token


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with async_session_factory() as session:
        yield session


async def get_current_admin(
    authorization: str | None = Header(default=None),
    session: AsyncSession = Depends(get_db),
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or missing credentials"
    )

    if not authorization or not authorization.startswith("Bearer "):
        raise unauthorized

    token = authorization.removeprefix("Bearer ").strip()
    try:
        payload = decode_access_token(token)
        user_id = uuid.UUID(payload.get("sub", ""))
    except (TokenError, ValueError):
        raise unauthorized

    user = await session.get(User, user_id)
    if user is None or user.role != UserRole.ADMIN or user.is_blocked:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized")

    return user


DbSession = Depends(get_db)
RequireAdmin = Depends(get_current_admin)

