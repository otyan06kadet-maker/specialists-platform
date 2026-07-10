"""
Роутер вебхуков — вынесен из webhooks/main.py в отдельный APIRouter, чтобы
эти же эндпоинты можно было подключить и в app/combined_main.py (упрощённый
однопроцессный деплой для Railway/Render), и в отдельном сервисе.
"""
from __future__ import annotations

from fastapi import APIRouter, Request, Response
from fastapi.responses import HTMLResponse

from app.db.session import async_session_factory
from app.models import PaymentProvider as PaymentProviderEnum
from app.services.payments.base import InvalidWebhookSignature, PaymentProviderError
from app.services.payments.factory import get_provider
from app.services.payments.service import apply_webhook_result
from app.services.verification import confirm_email_by_token

router = APIRouter()


@router.get("/verify-email", response_class=HTMLResponse)
async def verify_email(token: str) -> HTMLResponse:
    """
    Обработчик ссылки из письма подтверждения email (см. app/services/verification.py
    start_email_verification). Без этого эндпоинта ссылка из письма никуда не вела бы.
    """
    async with async_session_factory() as session:
        ok, message = await confirm_email_by_token(session, token)

    title = "Email подтверждён" if ok else "Не удалось подтвердить email"
    return HTMLResponse(
        f"<html><body style='font-family: sans-serif; text-align: center; padding-top: 4em;'>"
        f"<h2>{title}</h2><p>{message}</p>"
        f"<p>Вернитесь в Telegram-бот и продолжите — если email подтверждён, "
        f"напишите /check_email.</p></body></html>",
        status_code=200 if ok else 400,
    )


async def _handle(request: Request, provider_enum: PaymentProviderEnum) -> Response:
    raw_body = await request.body()
    headers = {k.lower(): v for k, v in request.headers.items()}

    try:
        provider_impl = get_provider(provider_enum)
        event = provider_impl.verify_and_parse_webhook(raw_body, headers)
    except InvalidWebhookSignature:
        return Response(status_code=400, content="invalid signature")
    except PaymentProviderError as exc:
        return Response(status_code=400, content=str(exc))

    async with async_session_factory() as session:
        await apply_webhook_result(
            session,
            provider=provider_enum,
            provider_transaction_id=event.provider_transaction_id,
            status=event.status,
            raw_payload=event.raw_payload,
        )

    return Response(status_code=200, content="ok")


@router.post("/webhooks/stripe")
async def stripe_webhook(request: Request) -> Response:
    return await _handle(request, PaymentProviderEnum.STRIPE)


@router.post("/webhooks/przelewy24")
async def przelewy24_webhook(request: Request) -> Response:
    return await _handle(request, PaymentProviderEnum.PRZELEWY24)


@router.post("/webhooks/payu")
async def payu_webhook(request: Request) -> Response:
    return await _handle(request, PaymentProviderEnum.PAYU)


@router.post("/webhooks/fondy")
async def fondy_webhook(request: Request) -> Response:
    return await _handle(request, PaymentProviderEnum.FONDY)


@router.get("/health")
async def health_check() -> dict[str, str]:
    return {"status": "ok"}
