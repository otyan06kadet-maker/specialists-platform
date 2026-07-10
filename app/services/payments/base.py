"""
Единый интерфейс для платёжных провайдеров (раздел 7 ТЗ):
Stripe / Przelewy24 / PayU / Fondy подключаются как реализации одного контракта,
остальной код (сервисы, боты, вебхуки) не знает о конкретном провайдере.
"""
from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class CheckoutSession:
    """Результат создания платежа у провайдера."""
    provider_transaction_id: str
    checkout_url: str
    raw_response: dict


@dataclass
class WebhookEvent:
    """Нормализованное событие от провайдера после проверки подписи."""
    provider_transaction_id: str
    status: str  # "succeeded" | "failed" | "pending"
    raw_payload: dict


class PaymentProviderError(Exception):
    """Ошибка взаимодействия с платёжным провайдером."""


class InvalidWebhookSignature(PaymentProviderError):
    """Подпись вебхука не прошла проверку — событие не должно обрабатываться."""


class PaymentProvider(ABC):
    name: str

    @abstractmethod
    async def create_checkout(
        self,
        amount: float,
        currency: str,
        description: str,
        success_url: str,
        cancel_url: str,
        metadata: dict,
    ) -> CheckoutSession:
        """Создаёт платёжную сессию и возвращает ссылку для оплаты."""

    @abstractmethod
    def verify_and_parse_webhook(self, raw_body: bytes, headers: dict) -> WebhookEvent:
        """
        Проверяет подпись вебхука (HMAC/секрет в зависимости от провайдера) и
        возвращает нормализованное событие. Бросает InvalidWebhookSignature при
        неудачной проверке — вызывающий код должен вернуть 4xx и не обрабатывать событие.
        """


def generate_idempotency_key() -> str:
    return str(uuid.uuid4())
