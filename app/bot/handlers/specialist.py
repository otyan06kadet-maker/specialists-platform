"""
Специалист (раздел 6 ТЗ): анкета — имя, город, услуги, опыт, цены,
портфолио, описание, ссылки. Профиль создаётся поверх уже
зарегистрированного (и верифицированного) пользователя.
"""
from __future__ import annotations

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

from app.bot.states import SpecialistOnboardingStates
from app.db.session import async_session_factory
from app.models import (
    ModerationDecision,
    PortfolioItem,
    SpecialistProfile,
    User,
    UserRole,
    VerificationStatus,
)
from app.services.audit import log_action

router = Router(name="specialist")

SKIP_KEYBOARD = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="Пропустить")]], resize_keyboard=True, one_time_keyboard=True
)
DONE_KEYBOARD = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="Готово")]], resize_keyboard=True, one_time_keyboard=True
)


@router.message(Command("become_specialist"))
async def start_specialist_onboarding(message: Message, state: FSMContext) -> None:
    async with async_session_factory() as session:
        result = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user = result.scalar_one_or_none()

        if user is None or not user.is_verified:
            await message.answer(
                "Сначала завершите базовую регистрацию (подтверждение телефона и email). "
                "Нажмите /start."
            )
            return

        existing = await session.execute(
            select(SpecialistProfile).where(SpecialistProfile.user_id == user.id)
        )
        if existing.scalar_one_or_none() is not None:
            await message.answer(
                "У вас уже есть анкета специалиста. Используйте /my_profile, чтобы посмотреть "
                "или отредактировать её."
            )
            return

    await message.answer(
        "Отлично! Заполним анкету специалиста.\n\nКак вас представить клиентам? (имя или название)"
    )
    await state.set_state(SpecialistOnboardingStates.waiting_for_name)


@router.message(SpecialistOnboardingStates.waiting_for_name)
async def specialist_name_entered(message: Message, state: FSMContext) -> None:
    name = (message.text or "").strip()
    if len(name) < 2:
        await message.answer("Укажите имя подлиннее, пожалуйста.")
        return
    await state.update_data(display_name=name)
    await message.answer("В каком городе (и, если нужно, районе) вы работаете?")
    await state.set_state(SpecialistOnboardingStates.waiting_for_city)


@router.message(SpecialistOnboardingStates.waiting_for_city)
async def specialist_city_entered(message: Message, state: FSMContext) -> None:
    parts = [p.strip() for p in (message.text or "").split(",", 1)]
    city = parts[0] if parts else ""
    district = parts[1] if len(parts) > 1 else None

    if not city:
        await message.answer("Укажите хотя бы город.")
        return

    await state.update_data(city=city, district=district)
    await message.answer(
        "Перечислите услуги через запятую (например: «сантехника, установка бойлеров, ремонт кранов»):"
    )
    await state.set_state(SpecialistOnboardingStates.waiting_for_services)


@router.message(SpecialistOnboardingStates.waiting_for_services)
async def specialist_services_entered(message: Message, state: FSMContext) -> None:
    services = [s.strip() for s in (message.text or "").split(",") if s.strip()]
    if not services:
        await message.answer("Укажите хотя бы одну услугу.")
        return

    await state.update_data(services=services)
    await message.answer("Сколько лет опыта? (укажите число, например: 5)")
    await state.set_state(SpecialistOnboardingStates.waiting_for_experience)


@router.message(SpecialistOnboardingStates.waiting_for_experience)
async def specialist_experience_entered(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip()
    try:
        years = int(text)
    except ValueError:
        await message.answer("Введите число, например: 5")
        return

    await state.update_data(experience_years=years)
    await message.answer(
        "Укажите диапазон цен (например: «300-800 грн»), либо нажмите «Пропустить».",
        reply_markup=SKIP_KEYBOARD,
    )
    await state.set_state(SpecialistOnboardingStates.waiting_for_price)


@router.message(SpecialistOnboardingStates.waiting_for_price)
async def specialist_price_entered(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip()
    price_note = None if text == "Пропустить" else text
    await state.update_data(price_note=price_note)
    await message.answer(
        "Расскажите о себе и своём подходе к работе (краткое описание для клиентов):",
        reply_markup=ReplyKeyboardRemove(),
    )
    await state.set_state(SpecialistOnboardingStates.waiting_for_description)


@router.message(SpecialistOnboardingStates.waiting_for_description)
async def specialist_description_entered(message: Message, state: FSMContext) -> None:
    description = (message.text or "").strip()
    if len(description) < 10:
        await message.answer("Опишите чуть подробнее, это поможет клиентам вам довериться.")
        return

    await state.update_data(description=description)
    await message.answer(
        "Есть ссылки на портфолио/соцсети/сайт? Пришлите через запятую или нажмите «Пропустить».",
        reply_markup=SKIP_KEYBOARD,
    )
    await state.set_state(SpecialistOnboardingStates.waiting_for_links)


@router.message(SpecialistOnboardingStates.waiting_for_links)
async def specialist_links_entered(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip()
    links = [] if text == "Пропустить" else [l.strip() for l in text.split(",") if l.strip()]
    await state.update_data(links=links, portfolio_photos=[])
    await message.answer(
        "Пришлите фото выполненных работ (можно несколько), затем напишите «Готово». "
        "Если фото пока нет — сразу напишите «Готово».",
        reply_markup=DONE_KEYBOARD,
    )
    await state.set_state(SpecialistOnboardingStates.uploading_portfolio)


@router.message(SpecialistOnboardingStates.uploading_portfolio, F.photo)
async def specialist_portfolio_photo(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    photos: list[str] = data.get("portfolio_photos", [])

    if len(photos) >= 10:
        await message.answer("Достигнут лимит в 10 фото. Напишите «Готово», чтобы продолжить.")
        return

    photos.append(message.photo[-1].file_id)
    await state.update_data(portfolio_photos=photos)
    await message.answer(f"Фото добавлено ({len(photos)}/10). Ещё или «Готово»?")


@router.message(SpecialistOnboardingStates.uploading_portfolio, F.text.lower() == "готово")
async def specialist_portfolio_done(message: Message, state: FSMContext) -> None:
    data = await state.get_data()

    summary = (
        "Проверьте анкету специалиста:\n\n"
        f"👤 Имя: {data.get('display_name')}\n"
        f"📍 Город: {data.get('city')}" + (f", {data['district']}" if data.get("district") else "") + "\n"
        f"🛠 Услуги: {', '.join(data.get('services', []))}\n"
        f"📈 Опыт: {data.get('experience_years')} лет\n"
        f"💰 Цены: {data.get('price_note') or '—'}\n"
        f"📝 Описание: {data.get('description')}\n"
        f"🔗 Ссылки: {', '.join(data.get('links', [])) or '—'}\n"
        f"📷 Фото портфолио: {len(data.get('portfolio_photos', []))}\n\n"
        "Отправить анкету на проверку?"
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Отправить", callback_data="specialist:confirm"),
                InlineKeyboardButton(text="❌ Отменить", callback_data="specialist:cancel"),
            ]
        ]
    )
    await message.answer(summary, reply_markup=kb)
    await state.set_state(SpecialistOnboardingStates.confirming)


@router.callback_query(SpecialistOnboardingStates.confirming, F.data == "specialist:cancel")
async def specialist_cancelled(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.message.edit_text("Заполнение анкеты отменено. Можно начать заново: /become_specialist")
    await callback.answer()


@router.callback_query(SpecialistOnboardingStates.confirming, F.data == "specialist:confirm")
async def specialist_confirmed(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()

    async with async_session_factory() as session:
        result = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = result.scalar_one()

        profile = SpecialistProfile(
            user_id=user.id,
            display_name=data["display_name"],
            city=data["city"],
            district=data.get("district"),
            services=data.get("services", []),
            experience_years=data.get("experience_years"),
            price_note=data.get("price_note"),
            description=data.get("description"),
            external_links=data.get("links", []),
            verification_status=VerificationStatus.PENDING,
        )
        session.add(profile)
        await session.flush()  # получаем profile.id до коммита

        for file_id in data.get("portfolio_photos", []):
            session.add(
                PortfolioItem(
                    specialist_id=profile.id,
                    file_url=file_id,  # на проде — конвертировать в постоянный URL (S3) фоновой задачей
                    moderation_decision=ModerationDecision.NEEDS_REVIEW,
                )
            )

        user.role = UserRole.SPECIALIST
        await session.commit()

        await log_action(
            session, "specialist.profile_created", actor_user_id=user.id,
            entity_type="specialist_profile", entity_id=profile.id,
        )

    await state.clear()
    await callback.message.edit_text(
        "🕓 Анкета отправлена на проверку администратору. Мы уведомим вас, когда она "
        "будет опубликована.\n\nПосле одобрения вам станут доступны заявки клиентов: /requests"
    )
    await callback.answer()
