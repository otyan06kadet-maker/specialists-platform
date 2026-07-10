"""
Автоматическая модерация (раздел 5 ТЗ). Часть заявок блокируется/пропускается
автоматически, часть уходит на ручную проверку админом через админ-панель.

Здесь — базовые эвристики. В проде стоит подключить:
- внешний NSFW-детектор для фото (например, через облачный API);
- более продвинутый спам/токсичность-классификатор (ML-модель или сторонний сервис).
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ModerationDecision, RequestStatus, ServiceRequest
from app.services.image_moderation import get_image_moderation_provider

# Базовый словарь для примера — на проде вынести в БД/конфиг и пополнять
BANNED_WORDS = {
    "казино", "ставки", "криптоинвестиции", "заработок без вложений",
}

SUSPICIOUS_LINK_PATTERN = re.compile(r"(https?://|t\.me/|bit\.ly/|@[a-zA-Z0-9_]{4,})", re.IGNORECASE)

MASS_REQUESTS_THRESHOLD = 5          # заявок за короткий период — признак накрутки
MASS_REQUESTS_WINDOW_MINUTES = 60


def _contains_banned_words(text: str) -> bool:
    lowered = text.lower()
    return any(word in lowered for word in BANNED_WORDS)


def _contains_suspicious_links(text: str) -> bool:
    return bool(SUSPICIOUS_LINK_PATTERN.search(text))


async def _is_duplicate(session: AsyncSession, request: ServiceRequest) -> bool:
    """Похожая заявка от того же автора за последние 24 часа (защита от повторов)."""
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    result = await session.execute(
        select(ServiceRequest).where(
            ServiceRequest.author_id == request.author_id,
            ServiceRequest.id != request.id,
            ServiceRequest.description == request.description,
            ServiceRequest.created_at >= since,
        )
    )
    return result.scalar_one_or_none() is not None


async def _is_mass_requesting(session: AsyncSession, request: ServiceRequest) -> bool:
    """Массовые заявки с одного аккаунта за короткое окно — вероятный спам/накрутка."""
    since = datetime.now(timezone.utc) - timedelta(minutes=MASS_REQUESTS_WINDOW_MINUTES)
    result = await session.execute(
        select(func.count(ServiceRequest.id)).where(
            ServiceRequest.author_id == request.author_id,
            ServiceRequest.created_at >= since,
        )
    )
    count = result.scalar_one()
    return count >= MASS_REQUESTS_THRESHOLD


async def _check_photos(bot, photos: list[str]) -> tuple[bool, bool]:
    """
    Скачивает фото через Bot API и прогоняет через image_moderation provider.
    Возвращает (has_flagged, all_checked):
    - has_flagged=True, если хотя бы одно фото помечено как неприемлемое;
    - all_checked=False, если bot не передан (например, при вызове вне контекста
      сообщения) — в этом случае фото не проверялись и решение стоит уводить на
      ручную модерацию, а не считать их «чистыми».
    """
    if bot is None or not photos:
        return False, bot is not None

    provider = get_image_moderation_provider()
    for file_id in photos:
        file = await bot.get_file(file_id)
        buffer = await bot.download_file(file.file_path)
        result = await provider.check_image(buffer.read())
        if result.is_flagged:
            return True, True

    return False, True


async def run_auto_moderation(session: AsyncSession, request: ServiceRequest, bot=None) -> ModerationDecision:
    """
    Возвращает решение и обновляет статус заявки:
    - AUTO_REJECTED  -> статус REJECTED
    - AUTO_APPROVED  -> статус PUBLISHED
    - NEEDS_REVIEW   -> статус остаётся ON_MODERATION, ждёт админа

    `bot` передаётся из хендлера (message.bot / callback.bot), чтобы можно было
    скачать фото и проверить их через image_moderation. Если bot не передан,
    заявки с фото по-прежнему уходят на ручную проверку (безопасный дефолт).
    """
    text = request.description or ""

    if _contains_banned_words(text):
        decision = ModerationDecision.AUTO_REJECTED
        request.status = RequestStatus.REJECTED
        request.moderation_notes = "Обнаружены запрещённые слова/спам-тематика."

    elif await _is_duplicate(session, request):
        decision = ModerationDecision.AUTO_REJECTED
        request.status = RequestStatus.REJECTED
        request.moderation_notes = "Повторяющаяся заявка (дубликат за последние 24 часа)."

    elif await _is_mass_requesting(session, request):
        decision = ModerationDecision.NEEDS_REVIEW
        request.status = RequestStatus.ON_MODERATION
        request.moderation_notes = "Похоже на массовые заявки с одного аккаунта — нужна ручная проверка."

    else:
        has_flagged, all_checked = await _check_photos(bot, request.photos)

        if has_flagged:
            decision = ModerationDecision.AUTO_REJECTED
            request.status = RequestStatus.REJECTED
            request.moderation_notes = "Фото содержит неприемлемый контент (18+/запрещённое)."
        elif request.photos and not all_checked:
            decision = ModerationDecision.NEEDS_REVIEW
            request.status = RequestStatus.ON_MODERATION
            request.moderation_notes = "Фото не удалось автоматически проверить — нужна ручная проверка."
        elif _contains_suspicious_links(text):
            decision = ModerationDecision.NEEDS_REVIEW
            request.status = RequestStatus.ON_MODERATION
            request.moderation_notes = "Содержит подозрительные ссылки — требуется ручная проверка."
        else:
            decision = ModerationDecision.AUTO_APPROVED
            request.status = RequestStatus.PUBLISHED
            request.moderation_notes = None

    request.moderation_decision = decision
    await session.commit()
    return decision
