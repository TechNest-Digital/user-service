from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from jwt import ExpiredSignatureError, InvalidTokenError

from app.core.exceptions import (
    CacheOperationError,
    DBError,
    TokenExpired,
    TokenInvalid,
    TokenNotFound,
    TokenRevoked,
    TokenTypeIncorrect,
)
from app.core.services.token import TokenService
from app.database.repositories.token import TokenRepo
from app.schemas.session import TokensDTO
from app.utils.jwt import JWTOperations
from tests.factories import make_token

# Unit-тесты TokenService: repo, cache и JWT заменены моками.
# Реальные Postgres/Redis/JWT проверяются в *_integration.py.
pytestmark = [pytest.mark.unit]

REFRESH_LIFETIME = 1800
ACCESS_LIFETIME = 300


@pytest.fixture
def cache_mock() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def repo_mock() -> AsyncMock:
    return AsyncMock(spec=TokenRepo)


@pytest.fixture
def jwt_mock() -> Mock:
    return Mock(spec=JWTOperations)


@pytest.fixture
def service(cache_mock, repo_mock, jwt_mock) -> TokenService:
    return TokenService(
        cache=cache_mock,
        repo=repo_mock,
        jwt=jwt_mock,
        refresh_lifetime=REFRESH_LIFETIME,
        access_lifetime=ACCESS_LIFETIME,
    )


@pytest.fixture
def user_id():
    return uuid4()


@pytest.fixture
def active_token(user_id):
    return make_token(user_id=user_id)


def _find_log(records: list[dict], *, action: str, reason: str) -> dict:
    # Ищем warning по action и reason: в логах этого сервиса это главные поля.
    for record in records:
        extra = record["extra"]
        if (
            record["message"] == "failed"
            and extra.get("action") == action
            and extra.get("reason") == reason
        ):
            return record
    raise AssertionError(f"log action={action!r}, reason={reason!r} not found")


# --- issue_tokens ----------------------------------------------------------


async def test_issue_tokens_saves_session_and_returns_pair(
    service, repo_mock, cache_mock, jwt_mock, user_id
):
    # Сервис должен собрать DTO, записать его в БД и кэш, а наружу отдать пару.
    jwt_mock.create.side_effect = ["access-jwt", "refresh-jwt"]

    result = await service.issue_tokens(user_id, device_id="device-1")

    assert result == TokensDTO(access_token="access-jwt", refresh_token="refresh-jwt")

    dto = repo_mock.add.call_args.args[0]
    assert dto.user_id == user_id
    assert dto.device_id == "device-1"
    assert dto.iat.tzinfo is not None
    assert dto.exp - dto.iat == timedelta(seconds=REFRESH_LIFETIME)

    repo_mock.add.assert_awaited_once_with(dto)
    repo_mock.commit.assert_awaited_once()
    cache_mock.add.assert_awaited_once_with(dto)

    access_claims = jwt_mock.create.call_args_list[0].args[0]
    refresh_claims = jwt_mock.create.call_args_list[1].args[0]

    assert access_claims["sub"] == str(user_id)
    assert access_claims["type"] == "access"
    assert access_claims["exp"] - access_claims["iat"] == timedelta(
        seconds=ACCESS_LIFETIME
    )

    assert refresh_claims["sub"] == str(user_id)
    assert refresh_claims["jti"] == str(dto.jti)
    assert refresh_claims["device_id"] == "device-1"
    assert refresh_claims["type"] == "refresh"


async def test_issue_tokens_without_device(service, repo_mock, jwt_mock, user_id):
    # device_id необязателен: None должен дойти и до DTO, и до claims.
    jwt_mock.create.side_effect = ["access-jwt", "refresh-jwt"]

    await service.issue_tokens(user_id, device_id=None)

    dto = repo_mock.add.call_args.args[0]
    assert dto.device_id is None
    assert jwt_mock.create.call_args_list[1].args[0]["device_id"] is None


async def test_issue_tokens_does_not_touch_cache_if_commit_fails(
    service, repo_mock, cache_mock, user_id
):
    # БД — источник истины: если commit упал, в кэш ничего не пишем.
    repo_mock.commit.side_effect = DBError()

    with pytest.raises(DBError):
        await service.issue_tokens(user_id, device_id="device-1")

    repo_mock.add.assert_awaited_once()
    cache_mock.add.assert_not_awaited()


# --- rotate ----------------------------------------------------------------


async def test_rotate_updates_jti_in_place(
    service, cache_mock, repo_mock, jwt_mock, active_token
):
    # Ротация не создаёт новую строку: она двигает jti у той же семьи.
    repo_mock.rotate_jti.return_value = True
    jwt_mock.create.side_effect = ["access-jwt", "refresh-jwt"]

    result = await service.rotate(active_token)

    assert result == TokensDTO(access_token="access-jwt", refresh_token="refresh-jwt")

    kwargs = repo_mock.rotate_jti.call_args.kwargs
    assert kwargs["old_jti"] == active_token.jti
    assert kwargs["new_jti"] != active_token.jti
    assert kwargs["exp"] - kwargs["iat"] == timedelta(seconds=REFRESH_LIFETIME)

    # INSERT-а быть не должно: строка в БД остаётся одна.
    repo_mock.add.assert_not_awaited()
    # На успешном пути лишний SELECT не нужен.
    repo_mock.find_by_jti.assert_not_awaited()


async def test_rotate_keeps_family_id(
    service, repo_mock, jwt_mock, active_token
):
    # Меняется голова семьи, family_id остаётся прежним.
    repo_mock.rotate_jti.return_value = True
    jwt_mock.create.side_effect = ["access-jwt", "refresh-jwt"]

    await service.rotate(active_token)

    refresh_claims = jwt_mock.create.call_args_list[1].args[0]
    assert refresh_claims["family_id"] == str(active_token.family_id)
    assert refresh_claims["jti"] != str(active_token.jti)


async def test_rotate_keeps_family_created_at(
    service, repo_mock, jwt_mock, active_token
):
    # Время начала семьи не едет вместе с ротацией: меняется только голова.
    repo_mock.rotate_jti.return_value = True
    jwt_mock.create.side_effect = ["access-jwt", "refresh-jwt"]

    await service.rotate(active_token)

    refresh_claims = jwt_mock.create.call_args_list[1].args[0]
    assert refresh_claims["family_created_at"] == int(
        active_token.family_created_at.timestamp()
    )


async def test_issue_tokens_sets_family_created_at(service, repo_mock, jwt_mock):
    # Новая семья начинается в момент выпуска токена.
    jwt_mock.create.side_effect = ["access-jwt", "refresh-jwt"]

    await service.issue_tokens(uuid4(), device_id="device-1")

    dto = repo_mock.add.call_args.args[0]
    assert dto.family_created_at == dto.iat.replace(microsecond=0)


async def test_rotate_replaces_cache_entry(
    service, cache_mock, repo_mock, jwt_mock, active_token
):
    # Ключ кэша общий на семью, но порядок тот же: чистим до commit,
    # пишем после, чтобы при ошибке коммита не осталось новой головы.
    repo_mock.rotate_jti.return_value = True
    jwt_mock.create.side_effect = ["access-jwt", "refresh-jwt"]

    await service.rotate(active_token)

    cache_mock.delete.assert_awaited_once_with(active_token, ignore=False)
    cache_mock.add.assert_awaited_once()
    new_dto = cache_mock.add.call_args.args[0]
    assert new_dto.jti != active_token.jti
    assert new_dto.family_id == active_token.family_id


async def test_rotate_revoked_token_raises(service, cache_mock, repo_mock):
    # UPDATE не сработал, в кэше пусто, а в БД строка есть и revoked:
    # это отозванная сессия, а не пропавший токен.
    revoked = make_token(revoked=True)
    repo_mock.rotate_jti.return_value = False
    cache_mock.get.return_value = None
    repo_mock.find_by_jti.return_value = revoked

    with pytest.raises(TokenRevoked):
        await service.rotate(revoked)

    repo_mock.add.assert_not_awaited()
    cache_mock.delete.assert_not_awaited()
    cache_mock.add.assert_not_awaited()


async def test_rotate_missing_token_raises_not_found(
    service, cache_mock, repo_mock, active_token
):
    # UPDATE не сработал и строки нет: jti неизвестен (или уже ротирован).
    repo_mock.rotate_jti.return_value = False
    cache_mock.get.return_value = None
    repo_mock.find_by_jti.return_value = None

    with pytest.raises(TokenNotFound):
        await service.rotate(active_token)

    repo_mock.add.assert_not_awaited()
    cache_mock.delete.assert_not_awaited()


async def test_rotate_writes_cache_in_order(
    service, cache_mock, repo_mock, jwt_mock, active_token
):
    # Порядок важен: старый ключ убираем до commit, новый пишем после.
    order = []

    async def mark_update(**kwargs):
        order.append("update")
        return True

    async def mark_commit():
        order.append("commit")

    async def mark_add(dto):
        order.append("cache_add")

    def mark_delete(*args, **kwargs):
        order.append("cache_delete")

    repo_mock.rotate_jti.side_effect = mark_update
    repo_mock.commit.side_effect = mark_commit
    cache_mock.add.side_effect = mark_add
    cache_mock.delete.side_effect = mark_delete
    jwt_mock.create.side_effect = ["access-jwt", "refresh-jwt"]

    await service.rotate(active_token)

    assert order == ["update", "cache_delete", "commit", "cache_add"]


async def test_rotate_cache_delete_error_propagates(
    service, cache_mock, repo_mock, jwt_mock, active_token
):
    # delete с ignore=False: сбой Redis должен дойти до вызывающего кода,
    # а commit — не состояться.
    repo_mock.rotate_jti.return_value = True
    jwt_mock.create.side_effect = ["access-jwt", "refresh-jwt"]
    cache_mock.delete.side_effect = CacheOperationError()

    with pytest.raises(CacheOperationError):
        await service.rotate(active_token)

    repo_mock.commit.assert_not_awaited()
    cache_mock.add.assert_not_awaited()


async def test_rotate_commit_error_propagates(
    service, cache_mock, repo_mock, jwt_mock, active_token
):
    # Если commit упал, новый ключ в кэш не пишем: БД — источник истины.
    repo_mock.rotate_jti.return_value = True
    jwt_mock.create.side_effect = ["access-jwt", "refresh-jwt"]
    repo_mock.commit.side_effect = DBError()

    with pytest.raises(DBError):
        await service.rotate(active_token)

    cache_mock.add.assert_not_awaited()


# --- decode ----------------------------------------------------------------


async def test_decode_access_token_returns_payload(service, jwt_mock):
    # Access-токен разбирается как есть, без превращения в DTO.
    payload = {"sub": str(uuid4()), "type": "access"}
    jwt_mock.decode.return_value = payload

    assert service.decode_access_token("token") == payload
    jwt_mock.decode.assert_called_once_with("token")


async def test_decode_refresh_token_returns_dto(service, jwt_mock, active_token):
    # sub из claims должен попасть в user_id через validation_alias.
    payload = {
        "sub": str(active_token.user_id),
        "jti": str(active_token.jti),
        "family_id": str(active_token.family_id),
        "family_created_at": active_token.family_created_at,
        "iat": active_token.iat,
        "exp": active_token.exp,
        "device_id": active_token.device_id,
        "type": "refresh",
    }
    jwt_mock.decode.return_value = payload

    result = service.decode_refresh_token("token")

    assert result == active_token


@pytest.mark.parametrize(
    "method_name", ["decode_access_token", "decode_refresh_token"]
)
async def test_decode_expired_token_raises(service, jwt_mock, method_name):
    # Срок действия истёк — доменная TokenExpired, а не ошибка PyJWT.
    jwt_mock.decode.side_effect = ExpiredSignatureError("expired")

    with pytest.raises(TokenExpired):
        getattr(service, method_name)("token")


@pytest.mark.parametrize(
    "method_name", ["decode_access_token", "decode_refresh_token"]
)
async def test_decode_invalid_token_raises(service, jwt_mock, method_name):
    # Битая подпись/формат — TokenInvalid.
    jwt_mock.decode.side_effect = InvalidTokenError("invalid")

    with pytest.raises(TokenInvalid):
        getattr(service, method_name)("token")


@pytest.mark.parametrize(
    "method_name, token_type",
    [
        ("decode_access_token", "refresh"),
        ("decode_refresh_token", "access"),
    ],
)
async def test_decode_wrong_token_type_raises(
    service, jwt_mock, method_name, token_type
):
    # Access нельзя выдать за refresh и наоборот.
    jwt_mock.decode.return_value = {"sub": str(uuid4()), "type": token_type}

    with pytest.raises(TokenTypeIncorrect):
        getattr(service, method_name)("token")


async def test_decode_refresh_token_malformed_claims_raises(service, jwt_mock):
    # Подпись валидна, но sub не UUID — это 401, а не 500.
    now = datetime.now(timezone.utc)
    jwt_mock.decode.return_value = {
        "sub": "not-a-uuid",
        "jti": str(uuid4()),
        "iat": now,
        "exp": now + timedelta(minutes=5),
        "type": "refresh",
    }

    with pytest.raises(TokenInvalid):
        service.decode_refresh_token("token")


# --- list_active_refresh_tokens --------------------------------------------


async def test_list_active_refresh_tokens_returns_repo_result(
    service, repo_mock, user_id, active_token
):
    # Сервис не фильтрует и не сортирует: это уже сделал репозиторий.
    repo_mock.find_active_tokens.return_value = [active_token]

    result = await service.list_active_refresh_tokens(user_id)

    assert result == [active_token]
    repo_mock.find_active_tokens.assert_awaited_once_with(user_id)
    repo_mock.find_by_jti.assert_not_awaited()


async def test_list_active_refresh_tokens_empty(service, repo_mock, user_id):
    # Пустой список — нормальный результат, не None.
    repo_mock.find_active_tokens.return_value = []

    assert await service.list_active_refresh_tokens(user_id) == []


async def test_list_active_refresh_tokens_propagates_db_error(
    service, repo_mock, user_id
):
    # Ошибку БД переводит RepoBase, сервис её не глотает.
    repo_mock.find_active_tokens.side_effect = DBError()

    with pytest.raises(DBError):
        await service.list_active_refresh_tokens(user_id)


async def test_list_active_refresh_tokens_does_not_touch_cache_or_jwt(
    service, repo_mock, cache_mock, jwt_mock, user_id
):
    # Список сессий читается из БД и не должен ходить в Redis или JWT.
    repo_mock.find_active_tokens.return_value = []

    await service.list_active_refresh_tokens(user_id)

    cache_mock.get.assert_not_awaited()
    cache_mock.add.assert_not_awaited()
    cache_mock.delete.assert_not_awaited()
    jwt_mock.create.assert_not_called()
    jwt_mock.decode.assert_not_called()


# --- logs ------------------------------------------------------------------


async def test_rotate_revoked_logs_warning(service, repo_mock, logs):
    # В логе должны быть action и jti, чтобы найти конкретную сессию.
    revoked = make_token(revoked=True)
    repo_mock.rotate_jti.return_value = False
    repo_mock.find_by_jti.return_value = revoked

    with pytest.raises(TokenRevoked):
        await service.rotate(revoked)

    record = _find_log(logs, action="rotate", reason="token_revoked")
    assert record["extra"]["layer"] == "core"
    assert record["extra"]["entity"] == "token"
    assert record["extra"]["jti"] == revoked.jti


async def test_rotate_missing_logs_warning(
    service, cache_mock, repo_mock, active_token, logs
):
    # Ненайденный jti логирует поиск в БД: action=find, как и в других местах.
    repo_mock.rotate_jti.return_value = False
    cache_mock.get.return_value = None
    repo_mock.find_by_jti.return_value = None

    with pytest.raises(TokenNotFound):
        await service.rotate(active_token)

    record = _find_log(logs, action="find", reason="token_not_found")
    assert record["extra"]["jti"] == active_token.jti


async def test_decode_expired_logs_warning(service, jwt_mock, logs):
    jwt_mock.decode.side_effect = ExpiredSignatureError("expired")

    with pytest.raises(TokenExpired):
        service.decode_access_token("token")

    record = _find_log(logs, action="decode", reason="token_expired")
    assert record["extra"]["layer"] == "core"


async def test_decode_invalid_logs_warning(service, jwt_mock, logs):
    jwt_mock.decode.side_effect = InvalidTokenError("invalid")

    with pytest.raises(TokenInvalid):
        service.decode_access_token("token")

    _find_log(logs, action="decode", reason="token_invalid")


async def test_decode_wrong_type_logs_warning(service, jwt_mock, logs):
    # user_id в логе помогает понять, чей токен пришёл не того типа.
    user_id = uuid4()
    jwt_mock.decode.return_value = {"sub": str(user_id), "type": "refresh"}

    with pytest.raises(TokenTypeIncorrect):
        service.decode_access_token("token")

    record = _find_log(logs, action="decode", reason="incorrect_type")
    assert record["extra"]["user_id"] == str(user_id)


async def test_decode_malformed_claims_logs_warning(service, jwt_mock, logs):
    now = datetime.now(timezone.utc)
    jwt_mock.decode.return_value = {
        "sub": "not-a-uuid",
        "jti": str(uuid4()),
        "iat": now,
        "exp": now + timedelta(minutes=5),
        "type": "refresh",
    }

    with pytest.raises(TokenInvalid):
        service.decode_refresh_token("token")

    _find_log(logs, action="decode", reason="malformed_claims")
