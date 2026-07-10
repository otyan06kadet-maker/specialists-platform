"""
Монетизация для специалиста (раздел 7 ТЗ): платное размещение и платное
поднятие анкеты. Оплата инициируется в боте, ссылка на оплату ведёт на
страницу провайдера; результат приходит через вебхук (app/webhooks/main.py)
и применяется автоматически (app/services/payments/service.py).
"""
from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import select

from app.config import settings
from app.db.session import async_session_factory
from app.models import PaymentProvider as PaymentProviderEnum
from app.models import PaymentType, SpecialistProfile, User
from app.services.payments.base import PaymentProviderError
from app.services.payments.service import DEFAULT_PRICING, create_payment

router = Router(name="payments")

# Провайдер по умолчанию для оплаты из бота. Если для пользователя важен
# конкретный локальный способ оплаты — можно расширить до выбора провайдера
# отдельным шагом (инлайн-кнопки Stripe/P24/PayU/Fondy).
DEFAULT_PROVIDER = PaymentProviderEnum.STRIPE


@router.message(Command("promote"))
async def show_promote_options(message: Message) -> None:
    async with async_session_factory() as session:
        result = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user = result.scalar_one_or_none()

        if user is None:
            await message.answer("Сначала зарегистрируйтесь: /start")
            return

        result = await session.execute(
            select(SpecialistProfile).where(SpecialistProfile.user_id == user.id)
        )
        profile = result.scalar_one_or_none()

        if profile is None:
            await message.answer("Эта функция для специалистов. Заполните анкету: /become_specialist")
            return

    listing_price = DEFAULT_PRICING[PaymentType.PROFILE_LISTING]
    boost_price = DEFAULT_PRICING[PaymentType.PROFILE_BOOST]

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(
                text=f"📌 Разместить анкету — {listing_price[0]:.0f} {listing_price[1]} / 30 дн.",
                callback_data=f"pay:{PaymentType.PROFILE_LISTING.value}:{profile.id}",
            )],
            [InlineKeyboardButton(
                text=f"🚀 Поднять анкету — {boost_price[0]:.0f} {boost_price[1]} / 7 дн.",
                callback_data=f"pay:{PaymentType.PROFILE_BOOST.value}:{profile.id}",
            )],
        ]
    )
    await message.answer(
        "Выберите вариант продвижения анкеты:\n\n"
        "📌 Размещение — анкета становится видимой в поиске.\n"
        "🚀 Поднятие — анкета показывается выше остальных на 7 дней.",
        reply_markup=kb,
    )


@router.callback_query(F.data.startswith("pay:"))
async def initiate_payment(callback: CallbackQuery) -> None:
    _, payment_type_value, profile_id = callback.data.split(":", 2)
    payment_type = PaymentType(payment_type_value)

    async with async_session_factory() as session:
        result = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = result.scalar_one()

        try:
            payment, checkout_url = await create_payment(
                session,
                user_id=user.id,
                payment_type=payment_type,
                provider=DEFAULT_PROVIDER,
                success_url=f"{settings.public_base_url}/payments/success",
                cancel_url=f"{settings.public_base_url}/payments/cancel",
                related_entity_type="specialist_profile",
                related_entity_id=profile_id,
            )
        except PaymentProviderError:
            await callback.message.answer(
                "⚠️ Оплата временно недоступна (провайдер не настроен). Попробуйте позже "
                "или обратитесь в поддержку."
            )
            await callback.answer()
            return

    await callback.message.answer(
        f"Для оплаты перейдите по ссылке:\n{checkout_url}\n\n"
        "После успешной оплаты анкета обновится автоматически в течение нескольких секунд."
    )
    await callback.answer()
