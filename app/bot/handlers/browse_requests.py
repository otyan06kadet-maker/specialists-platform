"""
Специалист просматривает опубликованные заявки (по своему городу) и
откликается на них (раздел 2, 6 ТЗ). Один специалист — один отклик на заявку.
"""
from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.bot.states import RespondToRequestStates
from app.db.session import async_session_factory
from app.models import (
    RequestResponse,
    RequestStatus,
    ResponseStatus,
    ServiceRequest,
    SpecialistProfile,
    User,
    VerificationStatus,
)
from app.services.audit import log_action

router = Router(name="browse_requests")

PAGE_SIZE = 5


async def _get_verified_specialist(session, telegram_id: int) -> SpecialistProfile | None:  # type: ignore[no-untyped-def]
    result = await session.execute(select(User).where(User.telegram_id == telegram_id))
    user = result.scalar_one_or_none()
    if user is None:
        return None

    result = await session.execute(
        select(SpecialistProfile).where(SpecialistProfile.user_id == user.id)
    )
    return result.scalar_one_or_none()


@router.message(Command("requests"))
async def list_requests(message: Message) -> None:
    async with async_session_factory() as session:
        specialist = await _get_verified_specialist(session, message.from_user.id)

        if specialist is None:
            await message.answer(
                "Эта команда — для специалистов. Заполните анкету: /become_specialist"
            )
            return

        if specialist.verification_status != VerificationStatus.VERIFIED:
            await message.answer(
                "Ваша анкета ещё не прошла проверку администратором. "
                "Как только она будет одобрена, вам станут доступны заявки клиентов."
            )
            return

        # заявки в своём городе, на которые ещё нет отклика от этого специалиста
        already_responded_subq = (
            select(RequestResponse.request_id)
            .where(RequestResponse.specialist_id == specialist.id)
        )
        result = await session.execute(
            select(ServiceRequest)
            .where(
                ServiceRequest.status == RequestStatus.PUBLISHED,
                ServiceRequest.city == specialist.city,
                ServiceRequest.id.not_in(already_responded_subq),
            )
            .order_by(ServiceRequest.created_at.desc())
            .limit(PAGE_SIZE)
        )
        requests_list = result.scalars().all()

        if not requests_list:
            await message.answer("Пока нет новых заявок в вашем городе. Загляните позже!")
            return

        for req in requests_list:
            text = (
                f"📝 {req.description}\n"
                f"📍 {req.city}" + (f", {req.district}" if req.district else "") + "\n"
                f"🗓 Опубликована: {req.created_at:%d.%m.%Y}"
            )
            kb = InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text="Откликнуться", callback_data=f"respond:{req.id}")]]
            )
            await message.answer(text, reply_markup=kb)


@router.callback_query(F.data.startswith("respond:"))
async def start_response(callback: CallbackQuery, state: FSMContext) -> None:
    request_id = callback.data.split(":", 1)[1]
    await state.update_data(request_id=request_id)
    await callback.message.answer("Напишите сопроводительное сообщение клиенту (что предлагаете, сроки и т.п.):")
    await state.set_state(RespondToRequestStates.entering_message)
    await callback.answer()


@router.message(RespondToRequestStates.entering_message)
async def response_message_entered(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip()
    if len(text) < 5:
        await message.answer("Напишите чуть подробнее.")
        return

    await state.update_data(response_message=text)
    await message.answer("Укажите вашу цену за эту работу (число, например: 750):")
    await state.set_state(RespondToRequestStates.entering_price)


@router.message(RespondToRequestStates.entering_price)
async def response_price_entered(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip().replace(",", ".")
    try:
        price = float(text)
    except ValueError:
        await message.answer("Введите цену числом, например: 750")
        return

    await state.update_data(proposed_price=price)
    data = await state.get_data()

    summary = (
        f"Ваш отклик:\n\n💬 {data['response_message']}\n💰 Цена: {price}\n\nОтправить клиенту?"
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Отправить", callback_data="response:confirm"),
                InlineKeyboardButton(text="❌ Отменить", callback_data="response:cancel"),
            ]
        ]
    )
    await message.answer(summary, reply_markup=kb)
    await state.set_state(RespondToRequestStates.confirming)


@router.callback_query(RespondToRequestStates.confirming, F.data == "response:cancel")
async def response_cancelled(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.message.edit_text("Отклик отменён.")
    await callback.answer()


@router.callback_query(RespondToRequestStates.confirming, F.data == "response:confirm")
async def response_confirmed(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()

    async with async_session_factory() as session:
        specialist = await _get_verified_specialist(session, callback.from_user.id)
        if specialist is None:
            await callback.message.edit_text("Профиль специалиста не найден.")
            await state.clear()
            await callback.answer()
            return

        response = RequestResponse(
            request_id=data["request_id"],
            specialist_id=specialist.id,
            message=data["response_message"],
            proposed_price=data["proposed_price"],
            status=ResponseStatus.SENT,
        )
        session.add(response)

        try:
            await session.commit()
        except IntegrityError:
            # уже откликались на эту заявку (UniqueConstraint) — тихая защита от гонки состояний
            await session.rollback()
            await callback.message.edit_text("Вы уже откликались на эту заявку ранее.")
            await state.clear()
            await callback.answer()
            return

        await log_action(
            session, "request.response_sent", actor_user_id=specialist.user_id,
            entity_type="request_response", entity_id=response.id,
        )

        service_request = await session.get(ServiceRequest, data["request_id"])
        if service_request is not None:
            author = await session.get(User, service_request.author_id)
            if author is not None:
                # мы уже внутри процесса бота — используем готовый Bot-объект,
                # а не HTTP-обёртку notify_user (та нужна процессам без aiogram Bot,
                # например админ-API — см. app/services/notifications.py)
                try:
                    await callback.bot.send_message(
                        chat_id=author.telegram_id,
                        text=(
                            f"📩 Новый отклик от специалиста «{specialist.display_name}» на вашу заявку!\n\n"
                            f"💬 {response.message}\n💰 Цена: {response.proposed_price}\n\n"
                            f"Контакты специалиста доступны после согласования — свяжитесь через бота."
                        ),
                    )
                except Exception:  # уведомление не должно ронять основной сценарий
                    pass

    await state.clear()
    await callback.message.edit_text("✅ Отклик отправлен клиенту!")
    await callback.answer()
