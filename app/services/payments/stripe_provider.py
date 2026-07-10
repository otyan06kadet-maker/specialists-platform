"""
Stripe — через официальный SDK (`pip install stripe`).
Документация: https://docs.stripe.com/api/checkout/sessions
"""
from __future__ import annotations

import stripe

from app.services.payments.base import (
    CheckoutSession,
    InvalidWebhookSignature,
    PaymentProvider,
    PaymentProviderError,
    WebhookEvent,
)


class StripeProvider(PaymentProvider):
    name = "stripe"

    def __init__(self, api_key: str, webhook_secret: str) -> None:
        self._webhook_secret = webhook_secret
        stripe.api_key = api_key

    async def create_checkout(
        self,
        amount: float,
        currency: str,
        description: str,
        success_url: str,
        cancel_url: str,
        metadata: dict,
    ) -> CheckoutSession:
        try:
            session = stripe.checkout.Session.create(
                mode="payment",
                line_items=[
                    {
                        "price_data": {
                            "currency": currency.lower(),
                            "unit_amount": int(round(amount * 100)),  # Stripe работает в центах
                            "product_data": {"name": description},
                        },
                        "quantity": 1,
                    }
                ],
                success_url=success_url,
                cancel_url=cancel_url,
                metadata=metadata,
            )
        except stripe.error.StripeError as exc:  # type: ignore[attr-defined]
            raise PaymentProviderError(str(exc)) from exc

        return CheckoutSession(
            provider_transaction_id=session.id,
            checkout_url=session.url,
            raw_response=session.to_dict() if hasattr(session, "to_dict") else dict(session),
        )

    def verify_and_parse_webhook(self, raw_body: bytes, headers: dict) -> WebhookEvent:
        signature = headers.get("stripe-signature", "")
        try:
            event = stripe.Webhook.construct_event(raw_body, signature, self._webhook_secret)
        except (stripe.error.SignatureVerificationError, ValueError) as exc:  # type: ignore[attr-defined]
            raise InvalidWebhookSignature(str(exc)) from exc

        obj = event["data"]["object"]
        # ВАЖНО: используем только события checkout.session.*, у которых obj["id"]
        # совпадает с provider_transaction_id (ID Checkout Session), который мы
        # сохраняем при создании платежа. У payment_intent.* событий свой ID
        # (pi_...), не совпадающий с session id — если добавлять их сюда, поиск
        # платежа в apply_webhook_result по provider_transaction_id не найдёт
        # запись и обновление статуса молча не произойдёт.
        status_map = {
            "checkout.session.completed": "succeeded",
            "checkout.session.expired": "failed",
            "checkout.session.async_payment_failed": "failed",
        }
        status = status_map.get(event["type"], "pending")

        return WebhookEvent(
            provider_transaction_id=obj.get("id", ""),
            status=status,
            raw_payload=event,
        )
