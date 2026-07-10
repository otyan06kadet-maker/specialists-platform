"""
Fondy (Украина) — Checkout API.
Документация: https://docs.fondy.eu/

ВАЖНО: сверьте набор полей и порядок формирования подписи с актуальной
документацией Fondy перед продакшеном (набор обязательных полей может
отличаться в зависимости от используемого сценария оплаты).
"""
from __future__ import annotations

import hashlib

import httpx

from app.services.payments.base import (
    CheckoutSession,
    InvalidWebhookSignature,
    PaymentProvider,
    PaymentProviderError,
    WebhookEvent,
)

FONDY_API_URL = "https://pay.fondy.eu/api/checkout/url/"


class FondyProvider(PaymentProvider):
    name = "fondy"

    def __init__(self, merchant_id: str, secret_key: str, response_url: str) -> None:
        self._merchant_id = merchant_id
        self._secret_key = secret_key
        self._response_url = response_url

    def _sign(self, fields: dict) -> str:
        """
        Подпись Fondy: конкатенация значений непустых полей (кроме response_signature_string),
        отсортированных по имени поля, + секретный ключ в начале, через '|', затем SHA1.
        """
        significant = {k: v for k, v in fields.items() if v not in (None, "") and k != "signature"}
        ordered_values = [str(significant[k]) for k in sorted(significant.keys())]
        raw = "|".join([self._secret_key] + ordered_values)
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()

    async def create_checkout(
        self,
        amount: float,
        currency: str,
        description: str,
        success_url: str,
        cancel_url: str,
        metadata: dict,
    ) -> CheckoutSession:
        order_id = metadata.get("payment_id", "")
        amount_minor = int(round(amount * 100))  # Fondy ожидает сумму в копейках

        request_fields = {
            "order_id": order_id,
            "merchant_id": self._merchant_id,
            "order_desc": description,
            "amount": str(amount_minor),
            "currency": currency,
            "response_url": success_url,
            "server_callback_url": self._response_url,
        }
        request_fields["signature"] = self._sign(request_fields)

        async with httpx.AsyncClient(timeout=15) as client:
            try:
                resp = await client.post(FONDY_API_URL, json={"request": request_fields})
                resp.raise_for_status()
            except httpx.HTTPError as exc:
                raise PaymentProviderError(str(exc)) from exc

        data = resp.json().get("response", {})
        if data.get("response_status") != "success":
            raise PaymentProviderError(f"Fondy error: {data.get('error_message')}")

        return CheckoutSession(
            provider_transaction_id=order_id,
            checkout_url=data["checkout_url"],
            raw_response=data,
        )

    def verify_and_parse_webhook(self, raw_body: bytes, headers: dict) -> WebhookEvent:
        import json

        payload = json.loads(raw_body)
        received_signature = payload.get("signature", "")

        expected_signature = self._sign(payload)
        if received_signature != expected_signature:
            raise InvalidWebhookSignature("Fondy signature mismatch")

        status_map = {
            "approved": "succeeded",
            "declined": "failed",
            "expired": "failed",
        }
        status = status_map.get(payload.get("order_status", ""), "pending")

        return WebhookEvent(
            provider_transaction_id=payload.get("order_id", ""),
            status=status,
            raw_payload=payload,
        )
