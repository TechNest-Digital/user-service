from collections.abc import AsyncGenerator
from uuid import UUID, uuid4

import pytest
import redis.asyncio as aioredis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.cache.token_cache import TokenCache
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
async def redis_client() -> AsyncGenerator[aioredis.Redis, None]:
    """Реальный Redis; skip, если он недоступен."""
    client = aioredis.Redis(
        host=REDIS_HOST,
        port=REDIS_PORT,
        db=REDIS_DB,
        decode_responses=True,
    )
    try:
        await client.ping()
    except Exception as exc:
        await client.aclose()
        pytest.skip(f"Redis is not available: {exc}")
    yield client
    await client.aclose()


@pytest.fixture
async def redis_namespace(redis_client: aioredis.Redis) -> AsyncGenerator[UUID, None]:
    """Уникальный user_id на тест; после теста чистим только его ключи."""
    user_id = uuid4()
    yield user_id
    pattern = f"token:refresh:{user_id}:*"
    keys = [key async for key in redis_client.scan_iter(match=pattern)]
    if keys:
        await redis_client.delete(*keys)


@pytest.fixture
async def sample_user(db_session: AsyncSession, redis_namespace: UUID) -> Users:
    """Пользователь, чьи ключи из Redis удалятся после теста."""
    # user_id совпадает с redis_namespace, поэтому cleanup сам найдёт все токены.
    user = make_user(user_id=redis_namespace)
    db_session.add(user)
    await db_session.flush()
    return user


@pytest.fixture
def token_service(db_session: AsyncSession, redis_client: aioredis.Redis) -> TokenService:
    """Реальный TokenService на тестовых Postgres, Redis и JWT."""
    return TokenService(
        cache=TokenCache(redis_client, ttl=settings.REFRESH_TOKEN_LIFETIME),
        repo=TokenRepo(db_session),
        jwt=JWTOperations(settings.JWT_SECRET, "HS256"),
        refresh_lifetime=settings.REFRESH_TOKEN_LIFETIME,
        access_lifetime=settings.ACCESS_TOKEN_LIFETIME,
    )
