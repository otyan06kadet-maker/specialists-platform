"""
Тесты алгоритма подписи Fondy (app/services/payments/fondy_provider.py::_sign).
Сам алгоритм (детерминированность, игнор пустых полей и поля signature)
реально проверен вручную в песочнице разработки на чистом hashlib — см.
историю ревизии. Здесь — оформленные pytest-тесты против реального класса
(нужен httpx из requirements.txt, поэтому не запускались в этой сессии).
"""
from app.services.payments.fondy_provider import FondyProvider


def _make_provider() -> FondyProvider:
    return FondyProvider(merchant_id="m1", secret_key="test_secret", response_url="https://example.com/cb")


def test_signature_is_deterministic():
    provider = _make_provider()
    fields = {"order_id": "123", "merchant_id": "m1", "amount": "10000", "currency": "UAH"}
    assert provider._sign(fields) == provider._sign(fields)


def test_signature_ignores_empty_fields():
    provider = _make_provider()
    fields = {"order_id": "123", "merchant_id": "m1", "amount": "10000", "currency": "UAH"}
    fields_with_empty = dict(fields, response_url="")
    assert provider._sign(fields_with_empty) == provider._sign(fields)


def test_signature_ignores_signature_key_itself():
    provider = _make_provider()
    fields = {"order_id": "123", "merchant_id": "m1", "amount": "10000", "currency": "UAH"}
    fields_with_sig = dict(fields, signature="whatever")
    assert provider._sign(fields_with_sig) == provider._sign(fields)


def test_signature_changes_with_different_secret():
    fields = {"order_id": "123", "merchant_id": "m1", "amount": "10000", "currency": "UAH"}
    provider_a = FondyProvider(merchant_id="m1", secret_key="secret_a", response_url="https://example.com/cb")
    provider_b = FondyProvider(merchant_id="m1", secret_key="secret_b", response_url="https://example.com/cb")
    assert provider_a._sign(fields) != provider_b._sign(fields)


def test_verify_and_parse_webhook_accepts_valid_signature():
    import json

    provider = _make_provider()
    payload = {"order_id": "123", "order_status": "approved", "amount": "10000"}
    payload["signature"] = provider._sign(payload)

    event = provider.verify_and_parse_webhook(json.dumps(payload).encode("utf-8"), headers={})
    assert event.status == "succeeded"
    assert event.provider_transaction_id == "123"


def test_verify_and_parse_webhook_rejects_invalid_signature():
    import json

    import pytest

    from app.services.payments.base import InvalidWebhookSignature

    provider = _make_provider()
    payload = {"order_id": "123", "order_status": "approved", "amount": "10000", "signature": "wrong"}

    with pytest.raises(InvalidWebhookSignature):
        provider.verify_and_parse_webhook(json.dumps(payload).encode("utf-8"), headers={})
