import asyncio

from sqlalchemy import text, URL
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase  

from app.config import settings
from app.utils.logger import logger

DATABASE_URL = URL.create(
    drivername='postgresql+asyncpg',
    username=settings.POSTGRES_USER,
    password=settings.POSTGRES_PASSWORD,
    host=settings.POSTGRES_SERVER,
    port=int(settings.POSTGRES_PORT),
    database=settings.POSTGRES_DB,
)
engine = create_async_engine(
    DATABASE_URL,
    pool_size=20,
    max_overflow=0,
    pool_timeout=40,
    echo=False,
    hide_parameters=True,
)

async_session = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


async def get_db():
    async with async_session() as session:
        yield session


async def wait_for_db(timeout_secs=30):
    start = asyncio.get_running_loop().time()

    while True:
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
                logger.info("Database is ready")
                return
        except Exception as e:
            if asyncio.get_running_loop().time() - start > timeout_secs:
                raise RuntimeError(f"Database not ready after {timeout_secs} seconds") from e

            logger.info("Waiting for database...")
            await asyncio.sleep(1)
