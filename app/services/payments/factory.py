from __future__ import annotations

from app.config import settings
from app.models import PaymentProvider as PaymentProviderEnum
from app.services.payments.base import PaymentProvider, PaymentProviderError
from app.services.payments.fondy_provider import FondyProvider
from app.services.payments.payu_provider import PayUProvider
from app.services.payments.przelewy24_provider import Przelewy24Provider
from app.services.payments.stripe_provider import StripeProvider

_provider_cache: dict[str, PaymentProvider] = {}


def get_provider(provider: PaymentProviderEnum) -> PaymentProvider:
    if provider.value in _provider_cache:
        return _provider_cache[provider.value]

    instance: PaymentProvider

    if provider == PaymentProviderEnum.STRIPE:
        if not settings.stripe_api_key:
            raise PaymentProviderError("Stripe is not configured (STRIPE_API_KEY missing)")
        instance = StripeProvider(
            api_key=settings.stripe_api_key,
            webhook_secret=settings.stripe_webhook_secret,
        )

    elif provider == PaymentProviderEnum.PRZELEWY24:
        if not settings.p24_merchant_id:
            raise PaymentProviderError("Przelewy24 is not configured")
        instance = Przelewy24Provider(
            merchant_id=settings.p24_merchant_id,
            pos_id=settings.p24_pos_id,
            crc=settings.p24_crc,
            api_key=settings.p24_api_key,
            report_url=f"{settings.payments_webhook_base_url}/przelewy24",
        )

    elif provider == PaymentProviderEnum.PAYU:
        if not settings.payu_client_id:
            raise PaymentProviderError("PayU is not configured")
        instance = PayUProvider(
            client_id=settings.payu_client_id,
            client_secret=settings.payu_client_secret,
            pos_id=settings.payu_pos_id,
            second_key=settings.payu_second_key,
            notify_url=f"{settings.payments_webhook_base_url}/payu",
        )

    elif provider == PaymentProviderEnum.FONDY:
        if not settings.fondy_merchant_id:
            raise PaymentProviderError("Fondy is not configured")
        instance = FondyProvider(
            merchant_id=settings.fondy_merchant_id,
            secret_key=settings.fondy_secret_key,
            response_url=f"{settings.payments_webhook_base_url}/fondy",
        )

    else:
        raise PaymentProviderError(f"Unknown provider: {provider}")

    _provider_cache[provider.value] = instance
    return instance
