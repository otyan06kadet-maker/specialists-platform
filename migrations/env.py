"""
Alembic env.py — подключён к нашим SQLAlchemy-моделям (app.models.Base) и
настройкам (app.config.settings.database_url), чтобы `alembic revision
--autogenerate` сравнивал схему БД с моделями автоматически.

Использует синхронный psycopg2-стиль URL для самого Alembic (даже если
приложение работает через asyncpg) — это стандартный паттерн: Alembic
запускает миграции синхронно через отдельный sync-engine.
"""
from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.config import settings
from app.models import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _sync_database_url() -> str:
    """Alembic работает синхронно — конвертируем asyncpg URL в psycopg2, если нужно."""
    url = settings.database_url
    return url.replace("postgresql+asyncpg://", "postgresql+psycopg2://")


config.set_main_option("sqlalchemy.url", _sync_database_url())


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
