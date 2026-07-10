"""
Подтверждение телефона и email (раздел 3 ТЗ).

Без подтверждения обоих контактов пользователь не может опубликовать заявку —
это проверяется в app/services/requests.py через User.is_verified.
"""
from __future__ import annotations

import asyncio
import logging
import secrets
import smtplib
import string
from datetime import datetime, timedelta, timezone
from email.mime.text import MIMEText

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import User

logger = logging.getLogger(__name__)


def _generate_numeric_code(length: int = 6) -> str:
    return "".join(secrets.choice(string.digits) for _ in range(length))


def _generate_url_token(length: int = 32) -> str:
    return secrets.token_urlsafe(length)


# ── Телефон ──────────────────────────────────────────────────

async def start_phone_verification(session: AsyncSession, user: User) -> str:
    """Генерирует код и сохраняет его с TTL. Код отправляется через Telegram-сообщение ботом."""
    code = _generate_numeric_code()
    user.phone_verification_code = code
    user.phone_verification_expires_at = datetime.now(timezone.utc) + timedelta(
        minutes=settings.verification_code_ttl_minutes
    )
    await session.commit()
    return code


async def confirm_phone(session: AsyncSession, user: User, submitted_code: str) -> tuple[bool, str]:
    if not user.phone_verification_code or not user.phone_verification_expires_at:
        return False, "Код не был запрошен. Нажмите «Отправить код» ещё раз."

    if datetime.now(timezone.utc) > user.phone_verification_expires_at:
        return False, "Срок действия кода истёк. Запросите новый код."

    if submitted_code.strip() != user.phone_verification_code:
        return False, "Неверный код. Проверьте и попробуйте снова."

    user.phone_verified = True
    user.phone_verification_code = None
    user.phone_verification_expires_at = None
    await session.commit()
    return True, "Номер телефона подтверждён."


# ── Email ────────────────────────────────────────────────────

async def start_email_verification(session: AsyncSession, user: User) -> tuple[str, bool]:
    """Генерирует токен, сохраняет и возвращает (ссылку подтверждения, удалось_ли_отправить)."""
    token = _generate_url_token()
    user.email_verification_token = token
    user.email_verification_expires_at = datetime.now(timezone.utc) + timedelta(hours=24)
    await session.commit()

    link = f"{settings.public_base_url}/verify-email?token={token}"
    sent = await _send_verification_email(user.email, link)
    return link, sent


async def _send_verification_email(to_email: str, link: str) -> bool:
    """
    Отправляет письмо через SMTP (settings.smtp_*). Если SMTP не настроен
    (пустой smtp_host — например, на этапе локальной разработки без реального
    почтового сервера), логирует ссылку в консоль вместо отправки, чтобы можно
    было продолжить тестировать сценарий регистрации вручную.

    Возвращает True при реальной успешной отправке или в dev-режиме без SMTP;
    False при ошибке отправки — тогда вызывающий код должен явно сообщить
    пользователю, а не делать вид, что письмо ушло (см. registration.py).
    """
    if not settings.smtp_host or settings.smtp_host == "smtp.example.com":
        logger.warning(
            "SMTP не настроен (SMTP_HOST) — письмо НЕ отправлено. Ссылка для %s: %s", to_email, link
        )
        return True  # dev-режим: не блокируем сценарий, но явно логируем, что письмо фиктивное

    message = MIMEText(
        f"Здравствуйте!\n\n"
        f"Для подтверждения email перейдите по ссылке:\n{link}\n\n"
        f"Ссылка действительна 24 часа. Если вы не запрашивали регистрацию — "
        f"просто проигнорируйте это письмо."
    )
    message["Subject"] = "Подтверждение email"
    message["From"] = settings.smtp_from
    message["To"] = to_email

    def _send_sync() -> None:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as client:
            client.starttls()
            if settings.smtp_user:
                client.login(settings.smtp_user, settings.smtp_password)
            client.send_message(message)

    try:
        # smtplib синхронный — уводим в отдельный поток, чтобы не блокировать event loop бота
        await asyncio.to_thread(_send_sync)
        return True
    except Exception as exc:  # noqa: BLE001 — сбой почты не должен ронять регистрацию с трейсбеком
        logger.warning("Не удалось отправить письмо на %s: %s", to_email, exc)
        return False


async def confirm_email_by_token(session: AsyncSession, token: str) -> tuple[bool, str]:
    result = await session.execute(
        select(User).where(User.email_verification_token == token)
    )
    user = result.scalar_one_or_none()

    if user is None:
        return False, "Ссылка недействительна."

    if user.email_verification_expires_at and datetime.now(timezone.utc) > user.email_verification_expires_at:
        return False, "Срок действия ссылки истёк. Запросите новое письмо."

    user.email_verified = True
    user.email_verification_token = None
    user.email_verification_expires_at = None
    await session.commit()
    return True, "Email подтверждён."
