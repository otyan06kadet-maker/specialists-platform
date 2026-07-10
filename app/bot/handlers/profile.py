"""
/profile — сводка по своему аккаунту (раздел 2 ТЗ: пользователь может
"переглядати" свой статус). Упоминается в приветственных сообщениях бота,
поэтому должен существовать.
"""
from __future__ import annotations

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message
from sqlalchemy import select

from app.db.session import async_session_factory
from app.models import SpecialistProfile, User

router = Router(name="profile")


@router.message(Command("profile"))
async def show_profile(message: Message) -> None:
    async with async_session_factory() as session:
        result = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user = result.scalar_one_or_none()

        if user is None:
            await message.answer("Вы ещё не зарегистрированы. Нажмите /start.")
            return

        lines = [
            "👤 <b>Ваш профиль</b>",
            "",
            f"Телефон: {user.phone or '—'} {'✅' if user.phone_verified else '❌ не подтверждён'}",
            f"Email: {user.email or '—'} {'✅' if user.email_verified else '❌ не подтверждён'}",
            f"Роль: {user.role.value}",
        ]

        if user.is_blocked:
            lines.append("\n⛔ Аккаунт заблокирован администратором.")
            if user.blocked_reason:
                lines.append(f"Причина: {user.blocked_reason}")

        result = await session.execute(
            select(SpecialistProfile).where(SpecialistProfile.user_id == user.id)
        )
        specialist = result.scalar_one_or_none()

        if specialist is not None:
            status_map = {
                "unverified": "не отправлена",
                "pending": "на проверке у администратора",
                "verified": "✅ проверена, видна клиентам",
                "rejected": "❌ отклонена",
            }
            lines += [
                "",
                "🛠 <b>Анкета специалиста</b>",
                f"Имя: {specialist.display_name}",
                f"Город: {specialist.city}",
                f"Услуги: {', '.join(specialist.services) or '—'}",
                f"Статус проверки: {status_map.get(specialist.verification_status.value, specialist.verification_status.value)}",
                f"Рейтинг: {specialist.rating_avg} ({specialist.reviews_count} отзывов)",
            ]
            lines.append("\nПоказать заявки клиентов: /requests · Продвинуть анкету: /promote")
        elif user.is_verified:
            lines.append("\nСтать специалистом: /become_specialist")

        if not user.is_verified:
            lines.append("\nЗавершите регистрацию (подтверждение телефона/email): /start")

    await message.answer("\n".join(lines))
