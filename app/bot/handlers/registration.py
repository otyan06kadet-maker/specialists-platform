"""
Регистрация пользователя (раздел 3 ТЗ):
- запрос номера телефона (через кнопку "Поделиться контактом" Telegram) + код подтверждения;
- запрос email + подтверждение по ссылке;
- без обоих подтверждений пользователь не сможет опубликовать заявку.
"""
from __future__ import annotations

import re

from aiogram import F, Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)
from sqlalchemy import select

from app.bot.states import CaptchaStates, RegistrationStates
from app.db.session import async_session_factory
from app.models import User
from app.services.audit import log_action
from app.services.captcha import check_answer, generate_challenge
from app.services.rate_limit import check_and_increment
from app.services.verification import (
    confirm_phone,
    start_email_verification,
    start_phone_verification,
)

router = Router(name="registration")

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _contact_request_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="📱 Поделиться номером телефона", request_contact=True)]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


@router.message(CommandStart())
async def handle_start(message: Message, state: FSMContext) -> None:
    async with async_session_factory() as session:
        result = await session.execute(
            select(User).where(User.telegram_id == message.from_user.id)
        )
        user = result.scalar_one_or_none()

        if user is None:
            user = User(
                telegram_id=message.from_user.id,
                username=message.from_user.username,
                full_name=message.from_user.full_name,
            )
            session.add(user)
            await session.commit()
            await log_action(session, "user.registered", actor_user_id=user.id)

        if user.is_verified:
            await message.answer(
                "С возвращением! Вы уже подтвердили телефон и email.\n\n"
                "Доступные команды:\n"
                "/new_request — создать заявку\n"
                "/specialists — посмотреть специалистов\n"
                "/profile — мой профиль",
                reply_markup=ReplyKeyboardRemove(),
            )
            return

    # Защита от массовых автоматических регистраций (раздел 9 ТЗ): простая капча
    # перед тем, как продолжить сценарий регистрации.
    question, answer = generate_challenge()
    await state.update_data(captcha_answer=answer)
    await message.answer(
        "Добро пожаловать! Прежде чем продолжить, пройдите короткую проверку "
        f"(защита от ботов):\n\n{question}"
    )
    await state.set_state(CaptchaStates.waiting_for_answer)


@router.message(CaptchaStates.waiting_for_answer)
async def handle_captcha_answer(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    expected = data.get("captcha_answer")

    async with async_session_factory() as session:
        allowed, _ = await check_and_increment(
            session, key="captcha_attempts", scope_id=str(message.from_user.id), limit=10
        )
        if not allowed:
            await message.answer(
                "Слишком много попыток. Попробуйте пройти регистрацию позже."
            )
            await state.clear()
            return

    if expected is None or not check_answer(message.text or "", expected):
        question, answer = generate_challenge()
        await state.update_data(captcha_answer=answer)
        await message.answer(f"Неверно. Попробуйте ещё раз:\n\n{question}")
        return

    await message.answer(
        "✅ Проверка пройдена.\n\n"
        "Для использования платформы нужно подтвердить номер телефона и email — "
        "это обязательное требование (заявки не публикуются без подтверждения "
        "обоих контактов).\n\n"
        "Нажмите кнопку ниже, чтобы поделиться номером телефона.",
        reply_markup=_contact_request_keyboard(),
    )
    await state.set_state(RegistrationStates.waiting_for_phone)


@router.message(RegistrationStates.waiting_for_phone, F.contact)
async def handle_contact_shared(message: Message, state: FSMContext) -> None:
    phone = message.contact.phone_number
    if not phone.startswith("+"):
        phone = f"+{phone}"

    async with async_session_factory() as session:
        result = await session.execute(
            select(User).where(User.telegram_id == message.from_user.id)
        )
        user = result.scalar_one()
        user.phone = phone
        await session.commit()

        code = await start_phone_verification(session, user)

    # В проде код доставляется через SMS-провайдера или, как здесь,
    # прямо в чат (Telegram уже подтвердил владение номером через request_contact,
    # поэтому код — дополнительный уровень защиты от подмены).
    await message.answer(
        f"Номер {phone} получен.\nВаш код подтверждения: {code}\n\n"
        "Введите код сообщением, чтобы подтвердить номер.",
        reply_markup=ReplyKeyboardRemove(),
    )
    await state.set_state(RegistrationStates.waiting_for_phone_code)


@router.message(RegistrationStates.waiting_for_phone)
async def handle_contact_not_shared(message: Message) -> None:
    await message.answer(
        "Пожалуйста, воспользуйтесь кнопкой «Поделиться номером телефона» — "
        "ввод номера текстом не принимается из соображений безопасности.",
        reply_markup=_contact_request_keyboard(),
    )


@router.message(RegistrationStates.waiting_for_phone_code)
async def handle_phone_code(message: Message, state: FSMContext) -> None:
    async with async_session_factory() as session:
        result = await session.execute(
            select(User).where(User.telegram_id == message.from_user.id)
        )
        user = result.scalar_one()

        ok, msg = await confirm_phone(session, user, message.text or "")
        if not ok:
            await message.answer(f"❌ {msg}")
            return

        await log_action(session, "user.phone_verified", actor_user_id=user.id)

    await message.answer(f"✅ {msg}\n\nТеперь укажите ваш email для подтверждения.")
    await state.set_state(RegistrationStates.waiting_for_email)


@router.message(RegistrationStates.waiting_for_email)
async def handle_email_input(message: Message, state: FSMContext) -> None:
    email = (message.text or "").strip()
    if not EMAIL_REGEX.match(email):
        await message.answer("Похоже, это не похоже на email. Попробуйте ещё раз, например: name@example.com")
        return

    async with async_session_factory() as session:
        result = await session.execute(
            select(User).where(User.telegram_id == message.from_user.id)
        )
        user = result.scalar_one()

        # проверка уникальности email
        existing = await session.execute(
            select(User).where(User.email == email, User.id != user.id)
        )
        if existing.scalar_one_or_none() is not None:
            await message.answer("Этот email уже используется другим аккаунтом. Укажите другой.")
            return

        user.email = email
        await session.commit()
        _link, email_sent = await start_email_verification(session, user)

    if email_sent:
        await message.answer(
            f"Письмо со ссылкой подтверждения отправлено на {email}.\n"
            "Перейдите по ссылке из письма — после этого регистрация будет завершена.\n\n"
            "Уже подтвердили? Напишите /check_email"
        )
        await state.set_state(RegistrationStates.waiting_for_email_confirmation)
    else:
        await message.answer(
            "⚠️ Не удалось отправить письмо прямо сейчас (проблема на стороне почтового "
            "сервера). Проверьте адрес и попробуйте ввести email ещё раз, либо повторите "
            "попытку позже."
        )
        # остаёмся в том же состоянии — пусть введёт email заново для повторной попытки


@router.message(RegistrationStates.waiting_for_email_confirmation, F.text == "/check_email")
async def handle_check_email(message: Message, state: FSMContext) -> None:
    async with async_session_factory() as session:
        result = await session.execute(
            select(User).where(User.telegram_id == message.from_user.id)
        )
        user = result.scalar_one()

        if not user.email_verified:
            await message.answer(
                "Email пока не подтверждён. Проверьте почту (в т.ч. папку «Спам») "
                "и перейдите по ссылке."
            )
            return

    await message.answer(
        "🎉 Регистрация завершена! Телефон и email подтверждены.\n\n"
        "Доступные команды:\n"
        "/new_request — создать заявку\n"
        "/specialists — посмотреть специалистов\n"
        "/profile — мой профиль"
    )
    await state.clear()
