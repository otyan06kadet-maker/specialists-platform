# Развёртывание

## Быстрый старт через Docker Compose

1. Скопируйте `.env.example` в `.env` и заполните хотя бы `BOT_TOKEN`.
   Для docker-compose используйте адреса сервисов, а не `localhost`:
   ```
   DATABASE_URL=postgresql+asyncpg://postgres:postgres@postgres:5432/specialists_platform
   REDIS_URL=redis://redis:6379/0
   PAYMENTS_WEBHOOK_BASE_URL=https://<ваш-домен>/webhooks
   PUBLIC_BASE_URL=https://<ваш-домен>
   ```
2. Запустите всё разом:
   ```bash
   docker compose up --build
   ```
   Это поднимет: PostgreSQL, Redis, применит миграции (`migrate`), запустит бота, админ-API (порт 8001) и сервис вебхуков/подтверждения email (порт 8002).
3. Создайте первого администратора (уже внутри контейнера бота/admin, у него тот же образ):
   ```bash
   docker compose exec admin python -m app.scripts.create_admin --email admin@example.com --password secret123
   ```
4. Получите JWT и проверьте API:
   ```bash
   curl -X POST http://localhost:8001/admin/auth/login \
     -H "Content-Type: application/json" \
     -d '{"email":"admin@example.com","password":"secret123"}'
   ```
   Открыть Swagger: http://localhost:8001/docs

## Локальный запуск без Docker (для разработки)

```bash
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt

# поднимите PostgreSQL и Redis локально (или через `docker compose up postgres redis`)
cp .env.example .env   # заполните BOT_TOKEN и т.д., адреса localhost подходят

alembic upgrade head   # применить миграции (после первого `alembic revision --autogenerate -m "init"`)

python -m app.scripts.create_admin --email admin@example.com --password secret123

# в отдельных терминалах:
python -m app.bot.main
uvicorn app.admin.main:app --reload --port 8001
uvicorn app.webhooks.main:app --reload --port 8002
```

## Первая миграция

В репозитории есть каркас Alembic (`alembic.ini`, `migrations/env.py`), но
сама первая миграция не сгенерирована — это нужно сделать один раз при
поднятой БД:

```bash
alembic revision --autogenerate -m "init"
alembic upgrade head
```

## Публичный домен и вебхуки

Провайдерам оплаты и почтовым ссылкам нужен публичный HTTPS-адрес, а не
`localhost`. На старте проще всего:
- задеплоить `webhooks` сервис на любой хостинг с доменом (Fly.io, Railway,
  VPS + nginx + certbot), либо
- на время разработки прокинуть локальный порт наружу через ngrok/cloudflared
  и указать полученный URL в `PAYMENTS_WEBHOOK_BASE_URL` / `PUBLIC_BASE_URL`.
