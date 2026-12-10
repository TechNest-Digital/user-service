from sqlalchemy.engine.url import URL
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from tests.config import (
    POSTGRES_DB,
    POSTGRES_PASSWORD,
    POSTGRES_PORT,
    POSTGRES_SERVER,
    POSTGRES_USER,
)


def build_engine() -> AsyncEngine:
    """Собрать engine для тестовой БД из единого тестового конфига."""
    url = URL.create(
        drivername="postgresql+asyncpg",
        username=POSTGRES_USER,
        password=POSTGRES_PASSWORD,
        host=POSTGRES_SERVER,
        port=POSTGRES_PORT,
        database=POSTGRES_DB,
    )
    return create_async_engine(
        url,
        pool_size=5,
        max_overflow=0,
        echo=False,
        hide_parameters=True,
    )
