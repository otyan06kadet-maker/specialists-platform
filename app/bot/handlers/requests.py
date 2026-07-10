"""
Создание заявки пользователем (раздел 4 ТЗ):
категория, описание, город/район, срок, бюджет, фото, контакты.
Ограничение: не более 3 заявок в сутки. Публикация требует подтверждённых
телефона и email, и заявка сначала уходит на модерацию (раздел 5).
"""
from __future__ import annotations

from datetime import datetime, timezone

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)
from sqlalchemy import select

from app.bot.states import CreateRequestStates
from app.db.session import async_session_factory
from app.models import Category, ModerationDecision, RequestStatus, ServiceRequest, User
from app.services.audit import log_action
from app.services.moderation import run_auto_moderation
from app.services.rate_limit import check_daily_request_limit

router = Router(name="requests")

SKIP_BUTTON = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="Пропустить")]], resize_keyboard=True, one_time_keyboard=True
)


@router.message(Command("new_request"))
async def start_new_request(message: Message, state: FSMContext) -> None:
    async with async_session_factory() as session:
        result = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user = result.scalar_one_or_none()

        if user is None or not user.is_verified:
            await message.answer(
                "Прежде чем создать заявку, нужно завершить регистрацию: подтвердить "
                "телефон и email. Нажмите /start."
            )
            return

        allowed, count = await check_daily_request_limit(session, str(user.id))
        if not allowed:
            await message.answer(
                "⛔ Вы достигли лимита в 3 заявки на сутки. Попробуйте создать новую "
                "заявку завтра."
            )
            return

        categories = (await session.execute(select(Category).where(Category.is_active.is_(True)))).scalars().all()

    if not categories:
        await message.answer("Категории пока не настроены. Обратитесь в поддержку.")
        return

    buttons = [
        [InlineKeyboardButton(text=c.name, callback_data=f"category:{c.id}")] for c in categories
    ]
    await message.answer(
        "Выберите категорию услуги:", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons)
    )
    await state.set_state(CreateRequestStates.choosing_category)


@router.callback_query(CreateRequestStates.choosing_category, F.data.startswith("category:"))
async def category_chosen(callback: CallbackQuery, state: FSMContext) -> None:
    category_id = callback.data.split(":", 1)[1]
    await state.update_data(category_id=category_id)
    await callback.message.edit_text("Опишите, что нужно сделать (задача, детали, пожелания):")
    await state.set_state(CreateRequestStates.entering_description)
    await callback.answer()


@router.message(CreateRequestStates.entering_description)
async def description_entered(message: Message, state: FSMContext) -> None:
    if not message.text or len(message.text.strip()) < 10:
        await message.answer("Опишите задачу чуть подробнее (минимум несколько слов).")
        return
    await state.update_data(description=message.text.strip())
    await message.answer("Укажите город и, если нужно, район (например: «Киев, Печерский район»):")
    await state.set_state(CreateRequestStates.entering_city)


@router.message(CreateRequestStates.entering_city)
async def city_entered(message: Message, state: FSMContext) -> None:
    parts = [p.strip() for p in (message.text or "").split(",", 1)]
    city = parts[0] if parts else ""
    district = parts[1] if len(parts) > 1 else None

    if not city:
        await message.answer("Укажите хотя бы город.")
        return

    await state.update_data(city=city, district=district)
    await message.answer(
        "Укажите срок выполнения (например: «до 15 июля» или «срочно»), "
        "либо нажмите «Пропустить».",
        reply_markup=SKIP_BUTTON,
    )
    await state.set_state(CreateRequestStates.entering_deadline)


@router.message(CreateRequestStates.entering_deadline)
async def deadline_entered(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip()
    deadline_note = None if text == "Пропустить" else text
    await state.update_data(deadline_note=deadline_note)
    await message.answer(
        "Укажите бюджет (например: «1000-1500 грн») или нажмите «Пропустить».",
        reply_markup=SKIP_BUTTON,
    )
    await state.set_state(CreateRequestStates.entering_budget)


@router.message(CreateRequestStates.entering_budget)
async def budget_entered(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip()
    budget_note = None if text == "Пропустить" else text
    await state.update_data(budget_note=budget_note)
    await message.answer(
        "Прикрепите фото (если нужно), затем напишите «Готово». "
        "Либо сразу напишите «Готово», если фото не нужны.",
        reply_markup=ReplyKeyboardRemove(),
    )
    await state.update_data(photos=[])
    await state.set_state(CreateRequestStates.uploading_photos)


@router.message(CreateRequestStates.uploading_photos, F.photo)
async def photo_uploaded(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    photos: list[str] = data.get("photos", [])

    if len(photos) >= 5:
        await message.answer("Достигнут лимит в 5 фото. Напишите «Готово», чтобы продолжить.")
        return

    file_id = message.photo[-1].file_id  # хранится Telegram file_id; конвертация в URL — на этапе загрузки в S3
    photos.append(file_id)
    await state.update_data(photos=photos)
    await message.answer(f"Фото добавлено ({len(photos)}/5). Ещё фото или «Готово»?")


@router.message(CreateRequestStates.uploading_photos, F.text.lower() == "готово")
async def photos_done(message: Message, state: FSMContext) -> None:
    await message.answer("Укажите контактные данные для связи (телефон/telegram/др.):")
    await state.set_state(CreateRequestStates.entering_contact)


@router.message(CreateRequestStates.entering_contact)
async def contact_entered(message: Message, state: FSMContext) -> None:
    if not message.text or len(message.text.strip()) < 3:
        await message.answer("Укажите корректные контактные данные.")
        return

    await state.update_data(contact_info=message.text.strip())
    data = await state.get_data()

    summary = (
        "Проверьте вашу заявку:\n\n"
        f"📝 Описание: {data.get('description')}\n"
        f"📍 Город: {data.get('city')}"
        + (f", {data['district']}" if data.get("district") else "")
        + "\n"
        f"⏳ Срок: {data.get('deadline_note') or '—'}\n"
        f"💰 Бюджет: {data.get('budget_note') or '—'}\n"
        f"📷 Фото: {len(data.get('photos', []))}\n"
        f"☎️ Контакт: {data.get('contact_info')}\n\n"
        "Опубликовать заявку на модерацию?"
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Опубликовать", callback_data="request:confirm"),
                InlineKeyboardButton(text="❌ Отменить", callback_data="request:cancel"),
            ]
        ]
    )
    await message.answer(summary, reply_markup=kb)
    await state.set_state(CreateRequestStates.confirming)


@router.callback_query(CreateRequestStates.confirming, F.data == "request:cancel")
async def request_cancelled(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.message.edit_text("Заявка отменена.")
    await callback.answer()


@router.callback_query(CreateRequestStates.confirming, F.data == "request:confirm")
async def request_confirmed(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()

    async with async_session_factory() as session:
        result = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = result.scalar_one()

        deadline = None  # свободный текст из data["deadline_note"] можно распарсить отдельным NLP-шагом при необходимости

        service_request = ServiceRequest(
            author_id=user.id,
            category_id=data["category_id"],
            description=data["description"],
            city=data["city"],
            district=data.get("district"),
            deadline=deadline,
            deadline_note=data.get("deadline_note"),
            budget_from=None,
            budget_to=None,
            budget_note=data.get("budget_note"),
            photos=data.get("photos", []),
            contact_info=data["contact_info"],
            status=RequestStatus.ON_MODERATION,
        )
        session.add(service_request)
        await session.commit()

        # Автоматическая проверка спама/запрещённого контента (раздел 5 ТЗ)
        decision = await run_auto_moderation(session, service_request, bot=callback.bot)
        await log_action(
            session,
            "request.created",
            actor_user_id=user.id,
            entity_type="service_request",
            entity_id=service_request.id,
            metadata={"moderation_decision": decision.value},
        )

    await state.clear()

    if decision == ModerationDecision.AUTO_APPROVED:
        text = "✅ Заявка прошла автоматическую проверку и опубликована!"
    elif decision == ModerationDecision.AUTO_REJECTED:
        text = "❌ Заявка отклонена автоматической проверкой (нарушение правил площадки)."
    else:
        text = "🕓 Заявка отправлена на модерацию. Мы уведомим вас о результате."

    await callback.message.edit_text(text)
    await callback.answer()
