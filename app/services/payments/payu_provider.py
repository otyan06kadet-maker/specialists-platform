"""
PayU — REST API v2.1 (OAuth + Orders).
Документация: https://developers.payu.com/en/restapi.html

ВАЖНО: сверьте актуальный формат подписи webhook (`OpenPayU-Signature`) и
эндпоинты OAuth с документацией конкретного региона PayU перед продакшеном.
"""
from __future__ import annotations

import hashlib
import json
import time

import httpx

from app.services.payments.base import (
    CheckoutSession,
    InvalidWebhookSignature,
    PaymentProvider,
    PaymentProviderError,
    WebhookEvent,
)

PAYU_API_BASE = "https://secure.payu.com"  # sandbox: https://secure.snd.payu.com


class PayUProvider(PaymentProvider):
    name = "payu"

    def __init__(self, client_id: str, client_secret: str, pos_id: str, second_key: str, notify_url: str) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._pos_id = pos_id
        self._second_key = second_key  # ключ для проверки подписи вебхука (MD5)
        self._notify_url = notify_url
        self._access_token: str | None = None
        self._token_expires_at: float = 0

    async def _get_access_token(self) -> str:
        if self._access_token and time.time() < self._token_expires_at:
            return self._access_token

        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(
                f"{PAYU_API_BASE}/pl/standard/user/oauth/authorize",
                data={
                    "grant_type": "client_credentials",
                    "client_id": self._client_id,
                    "client_secret": self._client_secret,
                },
            )
            resp.raise_for_status()
            data = resp.json()

        self._access_token = data["access_token"]
        self._token_expires_at = time.time() + int(data.get("expires_in", 3600)) - 30
        return self._access_token

    async def create_checkout(
        self,
        amount: float,
        currency: str,
        description: str,
        success_url: str,
        cancel_url: str,
        metadata: dict,
    ) -> CheckoutSession:
        token = await self._get_access_token()
        amount_minor = str(int(round(amount * 100)))  # PayU ожидает сумму в грошах/копейках

        order = {
            "notifyUrl": self._notify_url,
            "continueUrl": success_url,
            "customerIp": metadata.get("customer_ip", "127.0.0.1"),
            "merchantPosId": self._pos_id,
            "description": description,
            "currencyCode": currency,
            "totalAmount": amount_minor,
            "extOrderId": metadata.get("payment_id"),
            "products": [{"name": description, "unitPrice": amount_minor, "quantity": "1"}],
        }

        async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
            try:
                resp = await client.post(
                    f"{PAYU_API_BASE}/api/v2_1/orders",
                    json=order,
                    headers={"Authorization": f"Bearer {token}"},
                )
            except httpx.HTTPError as exc:
                raise PaymentProviderError(str(exc)) from exc

        # PayU обычно отвечает 302 с redirectUri, либо 200 с телом, содержащим orderId/redirectUri
        if resp.status_code in (301, 302, 303):
            checkout_url = resp.headers.get("Location", "")
            data = {"redirectUri": checkout_url}
        else:
            data = resp.json()
            checkout_url = data.get("redirectUri", "")

        return CheckoutSession(
            provider_transaction_id=data.get("orderId", metadata.get("payment_id", "")),
            checkout_url=checkout_url,
            raw_response=data,
        )

    def verify_and_parse_webhook(self, raw_body: bytes, headers: dict) -> WebhookEvent:
        signature_header = headers.get("openpayu-signature", "")
        parts = dict(item.split("=", 1) for item in signature_header.split(";") if "=" in item)
        received_signature = parts.get("signature", "")

        expected_signature = hashlib.md5(raw_body + self._second_key.encode("utf-8")).hexdigest()
        if received_signature != expected_signature:
            raise InvalidWebhookSignature("PayU signature mismatch")

        payload = json.loads(raw_body)
        order = payload.get("order", {})
        status_map = {
            "COMPLETED": "succeeded",
            "CANCELED": "failed",
            "REJECTED": "failed",
        }
        status = status_map.get(order.get("status", ""), "pending")

        return WebhookEvent(
            provider_transaction_id=order.get("orderId", ""),
            status=status,
            raw_payload=payload,
        )
