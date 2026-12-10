from collections.abc import AsyncGenerator
from uuid import UUID, uuid4

import pytest
import redis.asyncio as aioredis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.config import settings
from app.core.services.token import TokenService
from app.database.models import Users
from app.database.repositories.token import TokenRepo
from app.utils.jwt import JWTOperations
from tests.config import REDIS_DB, REDIS_HOST, REDIS_PORT
from tests.db import build_engine
from tests.factories import make_user


@pytest.fixture(scope="session")
async def db_engine() -> AsyncGenerator[AsyncEngine, None]:
    """Отдельный engine для integration-тестов core-слоя."""
    engine = build_engine()
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except Exception as exc:
        await engine.dispose()
        pytest.skip(f"Postgres is not available: {exc}")
    yield engine
    await engine.dispose()


@pytest.fixture
async def db_session(db_engine: AsyncEngine) -> AsyncGenerator[AsyncSession, None]:
    """Сессия в транзакции, которая откатывается после теста."""
    # savepoint нужен, чтобы commit() внутри сервиса не закрыл внешнюю транзакцию.
    async with db_engine.connect() as connection:
        transaction = await connection.begin()
        session = AsyncSession(
            bind=connection,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )
        try:
            yield session
        finally:
            await session.close()
            await transaction.rollback()


@pytest.fixture
async def sample_user(db_session: AsyncSession) -> Users:
    """Пользователь для тестов."""
    user = make_user()
    db_session.add(user)
    await db_session.flush()
    return user


@pytest.fixture
def token_service(db_session: AsyncSession) -> TokenService:
    """Реальный TokenService на тестовых Postgres и JWT."""
    return TokenService(
        repo=TokenRepo(db_session),
        jwt=JWTOperations(settings.JWT_SECRET, "HS256"),
        refresh_lifetime=settings.REFRESH_TOKEN_LIFETIME,
        access_lifetime=settings.ACCESS_TOKEN_LIFETIME,
    )
