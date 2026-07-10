from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    bot_token: str = ""
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/specialists_platform"
    redis_url: str = "redis://localhost:6379/0"

    # SMTP для подтверждения email
    smtp_host: str = "smtp.example.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "no-reply@example.com"

    # Лимиты (раздел 4, 9 ТЗ)
    max_requests_per_day: int = 3
    verification_code_ttl_minutes: int = 10

    # Публичный URL для ссылок подтверждения email
    public_base_url: str = "https://example.com"

    # Админ-панель: JWT-аутентификация (логин/пароль -> access token).
    admin_jwt_secret: str = "change-me-in-env-to-a-long-random-secret"
    admin_jwt_expire_minutes: int = 60 * 12

    # Секрет для одноразовой веб-формы создания первого админа (/admin/ui/setup) —
    # нужен, чтобы случайный человек с интернета не мог создать себе админ-доступ.
    # Задайте длинную случайную строку в .env; после создания первого админа
    # можно (не обязательно) сменить это значение.
    setup_secret: str = ""

    # Платежи (раздел 7 ТЗ) — заполняются только для реально используемых провайдеров
    stripe_api_key: str = ""
    stripe_webhook_secret: str = ""

    p24_merchant_id: int = 0
    p24_pos_id: int = 0
    p24_crc: str = ""
    p24_api_key: str = ""

    payu_client_id: str = ""
    payu_client_secret: str = ""
    payu_pos_id: str = ""
    payu_second_key: str = ""

    fondy_merchant_id: str = ""
    fondy_secret_key: str = ""

    payments_webhook_base_url: str = "https://example.com/webhooks"


settings = Settings()
