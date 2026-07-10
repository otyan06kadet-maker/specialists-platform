"""
/specialists — пользователь просматривает проверенных специалистов
(раздел 2 ТЗ: "переглядати спеціалістів"). Упоминается в приветственных
сообщениях бота, поэтому должен существовать.

Также здесь же — подача жалобы на специалиста (кнопка "🚩 Пожаловаться"):
без этого модель Complaint и вся инфраструктура жалоб в админке (раздел 8
ТЗ) были бы мёртвым кодом — пожаловаться было просто негде.
"""
from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import select

from app.bot.states import ComplaintStates, SearchSpecialistsStates
from app.db.session import async_session_factory
from app.models import Complaint, ComplaintTargetType, SpecialistProfile, User, VerificationStatus
from app.services.audit import log_action

router = Router(name="search_specialists")

PAGE_SIZE = 5


@router.message(Command("specialists"))
async def start_search(message: Message, state: FSMContext) -> None:
    await message.answer("В каком городе искать специалистов?")
    await state.set_state(SearchSpecialistsStates.waiting_for_city)


@router.message(SearchSpecialistsStates.waiting_for_city)
async def show_specialists(message: Message, state: FSMContext) -> None:
    city = (message.text or "").strip()
    if not city:
        await message.answer("Укажите название города.")
        return

    await state.clear()

    async with async_session_factory() as session:
        result = await session.execute(
            select(SpecialistProfile)
            .where(
                SpecialistProfile.city.ilike(city),
                SpecialistProfile.verification_status == VerificationStatus.VERIFIED,
            )
            # сначала поднятые платно (раздел 7 ТЗ), затем по рейтингу
            .order_by(SpecialistProfile.boosted_until.desc().nullslast(), SpecialistProfile.rating_avg.desc())
            .limit(PAGE_SIZE)
        )
        specialists = result.scalars().all()

    if not specialists:
        await message.answer(
            f"В городе «{city}» пока нет проверенных специалистов. Попробуйте другой город "
            "или загляните позже."
        )
        return

    for specialist in specialists:
        boosted = " 🚀" if specialist.boosted_until else ""
        lines = [
            f"👤 <b>{specialist.display_name}</b>{boosted}",
            f"📍 {specialist.city}" + (f", {specialist.district}" if specialist.district else ""),
            f"🛠 {', '.join(specialist.services) or '—'}",
        ]
        if specialist.experience_years:
            lines.append(f"📈 Опыт: {specialist.experience_years} лет")
        if specialist.price_note:
            lines.append(f"💰 {specialist.price_note}")
        if specialist.rating_avg:
            lines.append(f"⭐ {specialist.rating_avg} ({specialist.reviews_count} отзывов)")
        if specialist.description:
            lines.append(f"\n{specialist.description}")
        if specialist.external_links:
            lines.append("\n🔗 " + ", ".join(specialist.external_links))

        kb = InlineKeyboardMarkup(
            inline_keyboard=[[
                InlineKeyboardButton(text="🚩 Пожаловаться", callback_data=f"complain:specialist:{specialist.id}")
            ]]
        )
        await message.answer("\n".join(lines), reply_markup=kb)

    await message.answer(
        "Это специалисты, чья анкета прошла проверку. Чтобы оставить заявку и получать "
        "отклики от них напрямую: /new_request"
    )


@router.callback_query(F.data.startswith("complain:specialist:"))
async def start_complaint(callback: CallbackQuery, state: FSMContext) -> None:
    target_id = callback.data.split(":", 2)[2]
    await state.update_data(complaint_target_type="specialist", complaint_target_id=target_id)
    await state.set_state(ComplaintStates.entering_reason)
    await callback.message.answer(
        "Опишите, пожалуйста, в чём проблема — жалобу рассмотрит администратор."
    )
    await callback.answer()


@router.message(ComplaintStates.entering_reason)
async def complaint_reason_entered(message: Message, state: FSMContext) -> None:
    reason = (message.text or "").strip()
    if len(reason) < 5:
        await message.answer("Опишите чуть подробнее, в чём проблема.")
        return

    data = await state.get_data()
    await state.clear()

    async with async_session_factory() as session:
        result = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user = result.scalar_one_or_none()
        if user is None:
            await message.answer("Сессия истекла, начните заново: /start")
            return

        complaint = Complaint(
            reporter_id=user.id,
            target_type=ComplaintTargetType(data["complaint_target_type"]),
            target_id=data["complaint_target_id"],
            reason=reason,
        )
        session.add(complaint)
        await session.commit()
        await log_action(
            session, "complaint.created", actor_user_id=user.id,
            entity_type="complaint", entity_id=complaint.id,
        )

    await message.answer("✅ Жалоба отправлена администратору на рассмотрение. Спасибо!")
