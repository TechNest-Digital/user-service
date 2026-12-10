from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.exc import DisconnectionError, IntegrityError
from sqlalchemy.ext.asyncio.session import AsyncSession

from app.core.exceptions import DBError, DBIntegrityError
from app.database.db import Base
from app.database.models import RefreshTokens
from app.database.repositories.base import RepoBase

# Unit-тесты RepoBase: сессия заменена моком, реальный SQL проверяется
# отдельно в test_token_database_integration.py.
pytestmark = [pytest.mark.unit]


class DummyModel(Base):
    __abstract__ = True


class Repo(RepoBase):
    # __name__ этой таблицы попадает в логи, поэтому берём настоящую модель.
    _table = RefreshTokens


@pytest.fixture(scope="function")
def db_mock() -> AsyncMock:
    return AsyncMock(spec=AsyncSession)


@pytest.fixture
def dummy_model() -> DummyModel:
    return DummyModel()


@pytest.fixture
def repo(db_mock: AsyncMock) -> Repo:
    return Repo(db_mock)


def _find_log(records: list[dict], *, action: str) -> dict:
    # Ищем именно запись об ошибке с нужным action, чтобы не поймать debug-лог.
    for record in records:
        if record["message"] == "failed" and record["extra"].get("action") == action:
            return record
    raise AssertionError(f"log with action={action!r} and message='failed' not found")


async def test_save_success(repo, dummy_model, db_mock):
    # _save ничего не возвращает: его задача — add + flush без исключений.
    success_response = await repo._save(dummy_model)

    assert success_response is None
    db_mock.flush.assert_awaited_once()


async def test_execute_success(repo, dummy_model, db_mock):
    # execute возвращает Result синхронно, поэтому здесь MagicMock, а не AsyncMock.
    mock_result = MagicMock()
    db_mock.execute.return_value = mock_result

    response = await repo._execute(dummy_model, action="find")

    assert response is mock_result
    db_mock.execute.assert_awaited_once_with(dummy_model)


async def test_commit_success(repo, db_mock):
    # Успешный commit не должен вызывать rollback.
    await repo.commit()

    db_mock.commit.assert_awaited_once()
    db_mock.rollback.assert_not_awaited()


async def test_one_success(repo, dummy_model, db_mock):
    # _one достаёт одну строку через scalar_one_or_none.
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = dummy_model
    db_mock.execute.return_value = mock_result

    result = await repo._one("SELECT...")

    assert result is dummy_model
    mock_result.scalar_one_or_none.assert_called_once()


async def test_all_success(repo, dummy_model, db_mock):
    # _all разворачивает scalars().all() в обычный список.
    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = [dummy_model]
    db_mock.execute.return_value = mock_result

    result = await repo._all("SELECT...")

    assert result == [dummy_model]


async def test_save_integrity_error(repo, dummy_model, db_mock):
    # IntegrityError — это нарушение ограничений БД, наружу отдаём DBIntegrityError.
    db_mock.flush.side_effect = IntegrityError("INSERT", {}, Exception("duplicate"))

    with pytest.raises(DBIntegrityError):
        await repo._save(dummy_model)

    db_mock.rollback.assert_awaited_once()


async def test_save_unexpected_error(repo, dummy_model, db_mock):
    # Любая другая ошибка БД превращается в общий DBError.
    db_mock.flush.side_effect = DisconnectionError("INSERT", {}, Exception("lost"))

    with pytest.raises(DBError):
        await repo._save(dummy_model)

    db_mock.rollback.assert_awaited_once()


async def test_execute_integrity_error(repo, dummy_model, db_mock):
    # Те же правила перевода ошибок, но уже для execute.
    db_mock.execute.side_effect = IntegrityError("SELECT", {}, Exception("duplicate"))

    with pytest.raises(DBIntegrityError):
        await repo._execute(dummy_model, action="find")

    db_mock.rollback.assert_awaited_once()


async def test_execute_unexpected_error(repo, dummy_model, db_mock):
    # Ошибка соединения при execute — тоже DBError и rollback.
    db_mock.execute.side_effect = DisconnectionError("SELECT", {}, Exception("lost"))

    with pytest.raises(DBError):
        await repo._execute(dummy_model, action="find")

    db_mock.rollback.assert_awaited_once()


async def test_commit_unexpected_error(repo, db_mock):
    # Если commit не прошёл, сессия откатывается.
    db_mock.commit.side_effect = DisconnectionError("COMMIT", {}, Exception("lost"))

    with pytest.raises(DBError):
        await repo.commit()

    db_mock.rollback.assert_awaited_once()


async def test_commit_unknown_error(repo, db_mock):
    # Неизвестное исключение при commit тоже не должно утекать наружу как есть.
    db_mock.commit.side_effect = Exception("unexpected error")

    with pytest.raises(DBError):
        await repo.commit()

    db_mock.rollback.assert_awaited_once()


async def test_save_logs_integrity_error(repo, dummy_model, db_mock, logs):
    # В логе должны быть layer/table/action/reason — по ним ищут сбой в проде.
    db_mock.flush.side_effect = IntegrityError("INSERT", {}, Exception("duplicate"))

    with pytest.raises(DBIntegrityError):
        await repo._save(dummy_model)

    record = _find_log(logs, action="add")
    assert record["extra"]["layer"] == "db"
    assert record["extra"]["table"] == "RefreshTokens"
    assert record["extra"]["reason"] == "integrity_error"


async def test_commit_logs_failure(repo, db_mock, logs):
    # Для commit проверяем reason и то, что в запись попало само исключение.
    db_mock.commit.side_effect = Exception("unexpected error")

    with pytest.raises(DBError):
        await repo.commit()

    record = _find_log(logs, action="commit")
    assert record["extra"]["layer"] == "db"
    assert record["extra"]["table"] == "RefreshTokens"
    assert record["extra"]["reason"] == "db_error"
    assert record["exception"] is not None
