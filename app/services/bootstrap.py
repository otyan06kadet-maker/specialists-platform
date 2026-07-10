"""
Общая логика первоначальной настройки: создание/обновление админ-аккаунта +
посев базовых категорий услуг. Используется и из CLI (app/scripts/create_admin.py,
для тех, у кого есть доступ к консоли/shell), и из веб-формы
(app/admin/ui.py: /admin/ui/setup, для тех, у кого консоли нет — например,
разворачивание с телефона).
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Category, User, UserRole
from app.services.auth import hash_password

DEFAULT_CATEGORIES = [
    ("Ремонт и строительство", "remont"),
    ("Клининг", "klining"),
    ("Репетиторы", "repetitory"),
    ("IT и компьютерная помощь", "it-pomosch"),
    ("Красота и здоровье", "krasota-zdorove"),
    ("Грузоперевозки", "gruzoperevozki"),
    ("Другое", "drugoe"),
]


async def seed_default_categories_if_empty(session: AsyncSession) -> int:
    """Возвращает количество добавленных категорий (0, если таблица уже не пуста)."""
    count = (await session.execute(select(func.count(Category.id)))).scalar_one()
    if count > 0:
        return 0

    for name, slug in DEFAULT_CATEGORIES:
        session.add(Category(name=name, slug=slug, is_active=True))
    await session.commit()
    return len(DEFAULT_CATEGORIES)


async def any_admin_exists(session: AsyncSession) -> bool:
    result = await session.execute(select(func.count(User.id)).where(User.role == UserRole.ADMIN))
    return result.scalar_one() > 0


async def create_or_update_admin(session: AsyncSession, email: str, password: str) -> User:
    result = await session.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()

    if user is None:
        # telegram_id обязателен и уникален в схеме; для чисто веб-админов,
        # не связанных с Telegram-аккаунтом, используем отрицательный
        # синтетический ID, чтобы не пересекаться с реальными telegram_id.
        synthetic_id = -(abs(hash(email)) % 10**9 + 1)
        user = User(
            telegram_id=synthetic_id,
            email=email,
            email_verified=True,
            role=UserRole.ADMIN,
            hashed_password=hash_password(password),
        )
        session.add(user)
    else:
        user.role = UserRole.ADMIN
        user.hashed_password = hash_password(password)

    await session.commit()
    await seed_default_categories_if_empty(session)
    return user
