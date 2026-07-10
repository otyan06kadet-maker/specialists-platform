from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings

engine = create_async_engine(settings.database_url, echo=False, pool_pre_ping=True)

async_session_factory = async_sessionmaker(
    engine, class_=AsyncSession, expire_on_commit=False
)


async def get_session() -> AsyncSession:
    """
    Использование в хендлерах:
        async with get_session() as session:
            ...
    Совместимо и с FastAPI Depends, и с прямым вызовом из бота.
    """
    async with async_session_factory() as session:
        yield session
