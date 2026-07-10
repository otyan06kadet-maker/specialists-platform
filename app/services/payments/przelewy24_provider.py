"""
Przelewy24 (Польша) — REST API v3.
Документация: https://developers.przelewy24.pl/

ВАЖНО: перед продакшеном сверьте точные поля запроса/подписи с актуальной
документацией P24 — формат подписи (SHA384 от JSON с добавлением crc)
может отличаться в зависимости от версии API.
"""
from __future__ import annotations

import hashlib
import json

import httpx

from app.services.payments.base import (
    CheckoutSession,
    InvalidWebhookSignature,
    PaymentProvider,
    PaymentProviderError,
    WebhookEvent,
)

P24_API_BASE = "https://secure.przelewy24.pl/api/v1"  # sandbox: https://sandbox.przelewy24.pl/api/v1


class Przelewy24Provider(PaymentProvider):
    name = "przelewy24"

    def __init__(self, merchant_id: int, pos_id: int, crc: str, api_key: str, report_url: str) -> None:
        self._merchant_id = merchant_id
        self._pos_id = pos_id
        self._crc = crc
        self._api_key = api_key
        self._report_url = report_url  # urlStatus — куда P24 присылает вебхук

    def _register_signature(self, session_id: str, amount: int, currency: str) -> str:
        payload = {
            "sessionId": session_id,
            "merchantId": self._merchant_id,
            "amount": amount,
            "currency": currency,
            "crc": self._crc,
        }
        raw = json.dumps(payload, separators=(",", ":"))
        return hashlib.sha384(raw.encode("utf-8")).hexdigest()

    async def create_checkout(
        self,
        amount: float,
        currency: str,
        description: str,
        success_url: str,
        cancel_url: str,
        metadata: dict,
    ) -> CheckoutSession:
        session_id = metadata.get("payment_id") or metadata.get("session_id") or description
        amount_minor = int(round(amount * 100))  # P24 ожидает сумму в грошах

        body = {
            "merchantId": self._merchant_id,
            "posId": self._pos_id,
            "sessionId": session_id,
            "amount": amount_minor,
            "currency": currency,
            "description": description,
            "email": metadata.get("email", "no-reply@example.com"),
            "country": "PL",
            "urlReturn": success_url,
            "urlStatus": self._report_url,
            "sign": self._register_signature(session_id, amount_minor, currency),
        }

        async with httpx.AsyncClient(auth=(str(self._pos_id), self._api_key), timeout=15) as client:
            try:
                resp = await client.post(f"{P24_API_BASE}/transaction/register", json=body)
                resp.raise_for_status()
            except httpx.HTTPError as exc:
                raise PaymentProviderError(str(exc)) from exc

        data = resp.json()
        token = data["data"]["token"]
        checkout_url = f"https://secure.przelewy24.pl/trnRequest/{token}"

        return CheckoutSession(provider_transaction_id=session_id, checkout_url=checkout_url, raw_response=data)

    def verify_and_parse_webhook(self, raw_body: bytes, headers: dict) -> WebhookEvent:
        payload = json.loads(raw_body)

        expected = hashlib.sha384(
            json.dumps(
                {
                    "merchantId": payload.get("merchantId"),
                    "posId": payload.get("posId"),
                    "sessionId": payload.get("sessionId"),
                    "amount": payload.get("amount"),
                    "originAmount": payload.get("originAmount"),
                    "currency": payload.get("currency"),
                    "orderId": payload.get("orderId"),
                    "methodId": payload.get("methodId"),
                    "statement": payload.get("statement"),
                    "crc": self._crc,
                },
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()

        if payload.get("sign") != expected:
            raise InvalidWebhookSignature("P24 signature mismatch")

        # Само уведомление означает "оплата прошла" — P24 не шлёт notify на неудачные попытки.
        # Дополнительно рекомендуется вызвать /transaction/verify перед финальным подтверждением.
        return WebhookEvent(
            provider_transaction_id=str(payload.get("sessionId")),
            status="succeeded",
            raw_payload=payload,
        )
