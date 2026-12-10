from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
import redis.asyncio as aioredis
from sqlalchemy import event, update
from sqlalchemy.exc import OperationalError

from app.cache.token_cache import TokenCache
from app.config import settings
from app.core.exceptions import (
    CacheConnectionError,
    DBError,
    TokenExpired,
    TokenInvalid,
    TokenNotFound,
    TokenRevoked,
    TokenTypeIncorrect,
)
from app.core.services.token import TokenService
from app.core.usecases.session import SessionUseCase
from app.database.models import RefreshTokens
from app.database.repositories.token import TokenRepo
from app.schemas.session import TokensDTO
from app.utils.jwt import JWTOperations
from tests.config import REDIS_DB, REDIS_HOST
from tests.factories import make_token

# Интеграция SessionUseCase с настоящим TokenService и инфраструктурой.
# Expiry/type проверяются на декодировании, поэтому для них идём через decode.
pytestmark = [pytest.mark.integration]


@pytest.fixture
def usecase(token_service: TokenService) -> SessionUseCase:
    return SessionUseCase(token_service)


def _find_log(
    records: list[dict],
    *,
    message: str,
    action: str | None = None,
) -> dict:
    # В логах usecase и service общий контекст, поэтому ищем по message/action.
    for record in records:
        if record["message"] != message:
            continue
        if action is not None and record["extra"].get("action") != action:
            continue
        return record
    raise AssertionError(f"log message={message!r}, action={action!r} not found")


def _create_token(**overrides) -> str:
    # Собираем настоящий JWT, чтобы проверить входной слой refresh-флоу.
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(uuid4()),
        "iat": now,
        "exp": now + timedelta(minutes=5),
        "family_created_at": int(now.timestamp()),
        "type": "refresh",
    }
    payload.update(overrides)
    return JWTOperations(settings.JWT_SECRET, "HS256").create(payload)


async def _refresh_raw(
    token_service: TokenService,
    usecase: SessionUseCase,
    raw_token: str,
) -> TokensDTO:
    # Так выглядит реальный вход: сначала decode, потом usecase.
    token_dto = token_service.decode_refresh_token(raw_token)
    return await usecase.refresh(token_dto)


async def test_refresh_returns_new_token_pair(usecase, token_service, sample_user):
    # Успешный refresh: наружу уходит новая пара, старый jti больше не используется.
    first = await token_service.issue_tokens(sample_user.user_id, "device-1")
    old_dto = token_service.decode_refresh_token(first.refresh_token)

    result = await usecase.refresh(old_dto)

    assert isinstance(result, TokensDTO)
    assert result.access_token
    assert result.refresh_token

    new_dto = token_service.decode_refresh_token(result.refresh_token)
    assert new_dto.jti != old_dto.jti
    assert new_dto.user_id == old_dto.user_id
    assert new_dto.device_id == old_dto.device_id


async def test_refresh_logs_success(usecase, token_service, sample_user, logs):
    # В логе success должны быть layer, usecase и step — по ним ищут флоу.
    first = await token_service.issue_tokens(sample_user.user_id, "device-1")
    dto = token_service.decode_refresh_token(first.refresh_token)

    await usecase.refresh(dto)

    record = _find_log(logs, message="ok")
    assert record["extra"]["layer"] == "core"
    assert record["extra"]["usecase"] == "session"
    assert record["extra"]["step"] == "refresh"


async def test_refresh_revoked_token_raises_and_logs_warning(
    usecase, token_service, db_session, redis_client, sample_user, logs
):
    # Отозванная сессия не должна вернуть TokensDTO: это TokenRevoked.
    first = await token_service.issue_tokens(sample_user.user_id, "device-1")
    dto = token_service.decode_refresh_token(first.refresh_token)

    await db_session.execute(
        update(RefreshTokens)
        .where(RefreshTokens.jti == dto.jti)
        .values(revoked=True)
    )
    await db_session.flush()
    await TokenCache(redis_client, ttl=settings.REFRESH_TOKEN_LIFETIME).delete(dto.user_id, dto.family_id)

    with pytest.raises(TokenRevoked):
        await usecase.refresh(dto)

    record = _find_log(logs, message="failed", action="rotate")
    assert record["extra"]["reason"] == "token_revoked"
    assert record["extra"]["jti"] == dto.jti
    assert record["extra"]["usecase"] == "session"
    assert record["extra"]["step"] == "refresh"
    assert not any(r["message"] == "ok" for r in logs)


async def test_refresh_unknown_token_raises_not_found(usecase, sample_user, logs):
    # Токена нет ни в кэше, ни в БД — TokenNotFound и warning в логе.
    dto = make_token(user_id=sample_user.user_id)

    with pytest.raises(TokenNotFound):
        await usecase.refresh(dto)

    record = _find_log(logs, message="failed", action="find")
    assert record["extra"]["reason"] == "token_not_found"
    assert not any(r["message"] == "ok" for r in logs)


async def test_refresh_old_token_after_rotation_is_rejected(
    usecase, token_service, sample_user
):
    # Повторный refresh старым токеном — replay, он уже удалён.
    first = await token_service.issue_tokens(sample_user.user_id, "device-1")
    old_dto = token_service.decode_refresh_token(first.refresh_token)

    await usecase.refresh(old_dto)

    with pytest.raises(TokenNotFound):
        await usecase.refresh(old_dto)


async def test_refresh_propagates_db_error(
    usecase, token_service, db_session, sample_user, logs
):
    # Usecase не глотает ошибки БД: DBError должен дойти до обработчиков.
    first = await token_service.issue_tokens(sample_user.user_id, "device-1")
    dto = token_service.decode_refresh_token(first.refresh_token)

    # get_bind() отдаёт sync-connection, а её .engine — обычный Engine.
    sync_engine = db_session.get_bind().engine

    def fail_on_update(conn, cursor, statement, parameters, context, executemany):
        # Ротация теперь двигает строку UPDATE-ом, а не удаляет её.
        if statement.lstrip().upper().startswith("UPDATE"):
            raise OperationalError("UPDATE", parameters, Exception("db is down"))

    event.listen(sync_engine, "before_cursor_execute", fail_on_update)
    try:
        with pytest.raises(DBError):
            await usecase.refresh(dto)
    finally:
        event.remove(sync_engine, "before_cursor_execute", fail_on_update)

    assert not any(r["message"] == "ok" for r in logs)


async def test_refresh_propagates_cache_error(
    token_service, db_session, sample_user
):
    # Сбой Redis на delete(ignore=False) тоже не должен теряться.
    first = await token_service.issue_tokens(sample_user.user_id, "device-1")
    dto = token_service.decode_refresh_token(first.refresh_token)

    bad_client = aioredis.Redis(
        host=REDIS_HOST,
        port=1,
        db=REDIS_DB,
        socket_connect_timeout=1,
        socket_timeout=1,
    )
    bad_service = TokenService(
        cache=TokenCache(bad_client, ttl=settings.REFRESH_TOKEN_LIFETIME),
        repo=TokenRepo(db_session),
        jwt=JWTOperations(settings.JWT_SECRET, "HS256"),
        refresh_lifetime=settings.REFRESH_TOKEN_LIFETIME,
        access_lifetime=settings.ACCESS_TOKEN_LIFETIME,
    )
    bad_usecase = SessionUseCase(bad_service)

    try:
        with pytest.raises(CacheConnectionError):
            await bad_usecase.refresh(dto)
    finally:
        await bad_client.aclose()


async def test_refresh_expired_token_is_rejected_before_usecase(
    usecase, token_service, sample_user
):
    # SessionUseCase получает уже DTO, поэтому expiry ловится на decode.
    now = datetime.now(timezone.utc)
    raw_token = _create_token(
        sub=str(sample_user.user_id),
        iat=now - timedelta(minutes=2),
        exp=now - timedelta(minutes=1),
    )

    with pytest.raises(TokenExpired):
        await _refresh_raw(token_service, usecase, raw_token)


async def test_refresh_invalid_token_is_rejected_before_usecase(
    usecase, token_service
):
    # Битая подпись/формат — TokenInvalid, до rotate дело не доходит.
    with pytest.raises(TokenInvalid):
        await _refresh_raw(token_service, usecase, "not-a-jwt")


async def test_refresh_access_token_is_rejected_before_usecase(
    usecase, token_service, sample_user
):
    # Access-токен не должен приниматься как refresh.
    raw_token = _create_token(sub=str(sample_user.user_id), type="access")

    with pytest.raises(TokenTypeIncorrect):
        await _refresh_raw(token_service, usecase, raw_token)
