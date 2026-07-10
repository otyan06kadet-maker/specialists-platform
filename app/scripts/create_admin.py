"""
Создание/обновление админ-аккаунта + посев базовых категорий услуг.

Запуск (нужен доступ к консоли/shell — если его нет, используйте веб-форму
/admin/ui/setup, см. app/admin/ui.py и docs/DEPLOYMENT.md):
    python -m app.scripts.create_admin --email admin@example.com --password secret123
"""
from __future__ import annotations

import argparse
import asyncio

from app.db.session import async_session_factory
from app.services.bootstrap import create_or_update_admin


async def main_async(email: str, password: str) -> None:
    async with async_session_factory() as session:
        await create_or_update_admin(session, email, password)
    print(f"Готово: админ {email} создан/обновлён, базовые категории проверены/добавлены.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Создать или обновить админ-аккаунт")
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", required=True)
    args = parser.parse_args()

    asyncio.run(main_async(args.email, args.password))


if __name__ == "__main__":
    main()
