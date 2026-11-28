from collections.abc import AsyncGenerator

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.database.models import Users
from app.schemas.session import RefreshTokenDTO
from tests.db import build_engine
from tests.factories import make_token, make_user


@pytest.fixture(scope="session")
async def db_engine() -> AsyncGenerator[AsyncEngine, None]:
    """Engine для реального Postgres; skip, если БД недоступна."""
    # Один engine на весь прогон: таблицы уже созданы миграциями,
    # а тестам нужен только доступ к ним.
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
    """Сессия в транзакции, которая всегда откатывается после теста."""
    # Открываем внешнюю транзакцию. create_savepoint нужен, чтобы commit()
    # внутри теста не закрыл её: откат снаружи всё равно вернёт БД как было.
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
    """Реальная строка users, привязанная к тестовой транзакции."""
    # flush, а не commit: строка должна существовать для FK,
    # но после теста она всё равно откатится.
    user = make_user()
    db_session.add(user)
    await db_session.flush()
    return user


@pytest.fixture
def db_token(sample_user: Users) -> RefreshTokenDTO:
    """DTO токена, привязанный к реальному пользователю из БД."""
    # user_id берём у sample_user, иначе refresh_tokens не пройдёт по FK.
    return make_token(user_id=sample_user.user_id)
