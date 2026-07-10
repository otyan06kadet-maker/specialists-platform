"""
Создание платежей и обработка результата (раздел 7 ТЗ):
платное размещение анкеты, поднятие анкеты, доступ к заявкам, реклама, подписка.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Payment,
    PaymentProvider as PaymentProviderEnum,
    PaymentStatus,
    PaymentType,
    SpecialistProfile,
    Subscription,
)
from app.services.audit import log_action
from app.services.payments.base import PaymentProviderError
from app.services.payments.factory import get_provider

# Прайс-лист по умолчанию — вынести в БД/админку, если потребуется гибкое управление ценами.
DEFAULT_PRICING: dict[PaymentType, tuple[float, str]] = {
    PaymentType.PROFILE_LISTING: (199.0, "UAH"),
    PaymentType.PROFILE_BOOST: (99.0, "UAH"),
    PaymentType.REQUEST_ACCESS: (49.0, "UAH"),
    PaymentType.SUBSCRIPTION: (499.0, "UAH"),
    PaymentType.ADVERTISEMENT: (299.0, "UAH"),
}


async def create_payment(
    session: AsyncSession,
    user_id: uuid.UUID,
    payment_type: PaymentType,
    provider: PaymentProviderEnum,
    success_url: str,
    cancel_url: str,
    related_entity_type: str | None = None,
    related_entity_id: uuid.UUID | None = None,
    amount_override: float | None = None,
) -> tuple[Payment, str]:
    """Создаёт запись платежа (PENDING) и возвращает (Payment, checkout_url)."""
    amount, currency = DEFAULT_PRICING[payment_type]
    if amount_override is not None:
        amount = amount_override

    payment = Payment(
        user_id=user_id,
        type=payment_type,
        provider=provider,
        amount=amount,
        currency=currency,
        status=PaymentStatus.PENDING,
        related_entity_type=related_entity_type,
        related_entity_id=related_entity_id,
    )
    session.add(payment)
    await session.flush()  # получаем payment.id до вызова провайдера

    provider_impl = get_provider(provider)
    try:
        checkout = await provider_impl.create_checkout(
            amount=amount,
            currency=currency,
            description=f"{payment_type.value} #{payment.id}",
            success_url=success_url,
            cancel_url=cancel_url,
            metadata={"payment_id": str(payment.id)},
        )
    except PaymentProviderError:
        payment.status = PaymentStatus.FAILED
        await session.commit()
        raise

    payment.provider_transaction_id = checkout.provider_transaction_id
    payment.raw_provider_payload = checkout.raw_response
    await session.commit()

    return payment, checkout.checkout_url


async def apply_webhook_result(
    session: AsyncSession, provider: PaymentProviderEnum, provider_transaction_id: str, status: str, raw_payload: dict
) -> Payment | None:
    """
    Находит платёж по provider_transaction_id, обновляет статус и применяет
    побочный эффект (активация анкеты/поднятие/подписка) при успешной оплате.
    Идемпотентно: повторный вебхук с тем же статусом не применит эффект дважды.
    """
    result = await session.execute(
        select(Payment).where(
            Payment.provider == provider,
            Payment.provider_transaction_id == provider_transaction_id,
        )
    )
    payment = result.scalar_one_or_none()
    if payment is None:
        return None

    already_succeeded = payment.status == PaymentStatus.SUCCEEDED
    payment.raw_provider_payload = raw_payload

    if status == "succeeded":
        payment.status = PaymentStatus.SUCCEEDED
        if not already_succeeded:
            await _apply_side_effect(session, payment)
    elif status == "failed":
        payment.status = PaymentStatus.FAILED
    # "pending" — оставляем как есть, ждём финального события

    await session.commit()
    await log_action(
        session, "payment.webhook_processed", entity_type="payment", entity_id=payment.id,
        metadata={"status": status, "provider": provider.value},
    )
    return payment


async def _apply_side_effect(session: AsyncSession, payment: Payment) -> None:
    if payment.type == PaymentType.PROFILE_LISTING and payment.related_entity_id:
        profile = await session.get(SpecialistProfile, payment.related_entity_id)
        if profile:
            profile.is_listing_active = True
            profile.listing_expires_at = datetime.now(timezone.utc) + timedelta(days=30)

    elif payment.type == PaymentType.PROFILE_BOOST and payment.related_entity_id:
        profile = await session.get(SpecialistProfile, payment.related_entity_id)
        if profile:
            profile.boosted_until = datetime.now(timezone.utc) + timedelta(days=7)

    elif payment.type == PaymentType.SUBSCRIPTION and payment.related_entity_id:
        subscription = Subscription(
            specialist_id=payment.related_entity_id,
            plan_name="standard",
            is_active=True,
            ends_at=datetime.now(timezone.utc) + timedelta(days=30),
        )
        session.add(subscription)

    # PaymentType.REQUEST_ACCESS и ADVERTISEMENT обрабатываются в соответствующих
    # сервисах (например, разовая выдача доступа или перевод объявления в очередь
    # на одобрение админом — см. app/admin/routers/ads.py)
