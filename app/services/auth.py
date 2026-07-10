"""
Аутентификация админ-панели: пароли (bcrypt напрямую) + JWT-токены (PyJWT).

ВАЖНО: изначально хеширование шло через passlib.CryptContext(schemes=["bcrypt"]),
но у passlib (последний реальный релиз — 2020 год, по факту не поддерживается)
есть задокументированная нестыковка с bcrypt>=4.1.0 (2023): passlib пытается
прочитать bcrypt.__about__.__version__ для определения версии, а этот атрибут
в новых версиях bcrypt удалён — из-за этого либо шумные ошибки в логах, либо
в некоторых комбинациях версий реальный сбой хеширования/проверки пароля (то
есть либо создание админа, либо вход в админку могли бы не работать в
зависимости от того, какую версию bcrypt поставит pip). Раз requirements.txt
не фиксирует точную версию bcrypt, риск реален — поэтому используем bcrypt
напрямую, без passlib, и полностью убираем эту категорию риска.

Ограничение bcrypt: пароли длиннее 72 байт обрезаются (особенность алгоритма) —
для обычных паролей администратора это не проблема.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.config import settings

JWT_ALGORITHM = "HS256"


def hash_password(plain_password: str) -> str:
    # bcrypt >= 4.0 не обрезает пароли длиннее 72 байт молча, а бросает
    # ValueError — обрезаем сами, чтобы длинный пароль администратора не ронял
    # создание аккаунта необработанным исключением.
    password_bytes = plain_password.encode("utf-8")[:72]
    hashed = bcrypt.hashpw(password_bytes, bcrypt.gensalt())
    return hashed.decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        password_bytes = plain_password.encode("utf-8")[:72]
        return bcrypt.checkpw(password_bytes, hashed_password.encode("utf-8"))
    except ValueError:
        # хеш в БД повреждён/не bcrypt-формата — считаем пароль неверным, а не роняем запрос
        return False


def create_access_token(user_id: uuid.UUID, role: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "role": role,
        "iat": now,
        "exp": now + timedelta(minutes=settings.admin_jwt_expire_minutes),
    }
    return jwt.encode(payload, settings.admin_jwt_secret, algorithm=JWT_ALGORITHM)


class TokenError(Exception):
    pass


def decode_access_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.admin_jwt_secret, algorithms=[JWT_ALGORITHM])
    except jwt.PyJWTError as exc:
        raise TokenError(str(exc)) from exc
