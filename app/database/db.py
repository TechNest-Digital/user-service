import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase  # <-- импортируем современный класс

from app.config import settings
from app.utils.logger import logger

DATABASE_URL = f'postgresql+asyncpg://{settings.POSTGRES_USER}:{settings.POSTGRES_PASSWORD}@{settings.POSTGRES_SERVER}:5432/{settings.DATABASE}'

engine = create_async_engine(
    DATABASE_URL,
    pool_size=20,
    max_overflow=0,
    pool_timeout=40,
    echo=False,
)

async_session = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


# Современный базовый класс с идеальной поддержкой типов
class Base(DeclarativeBase):
    pass


async def get_db():
    async with async_session() as session:
        yield session


async def wait_for_db(timeout_secs=30):
    start = asyncio.get_event_loop().time()

    while True:
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
                logger.info("Database is ready")
                return
        except Exception as e:
            if asyncio.get_event_loop().time() - start > timeout_secs:
                raise RuntimeError("Database not ready after 30 seconds") from e

            logger.info("Waiting for database...")
            await asyncio.sleep(1)
