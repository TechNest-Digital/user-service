from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import event, func, select, update
from sqlalchemy.exc import OperationalError

from app.config import settings
from app.core.exceptions import (
    DBError,
    TokenExpired,
    TokenInvalid,
    TokenNotFound,
    TokenRevoked,
    TokenTypeIncorrect,
)
from app.database.models import RefreshTokens
from app.database.repositories.token import TokenRepo
from app.utils.jwt import JWTOperations
from tests.factories import make_token, make_user

# Интеграция TokenService с настоящими Postgres и JWT.
# Транзакция БД откатывается после каждого теста.
pytestmark = [pytest.mark.integration]


async def test_issue_tokens_persists_refresh_session(
    token_service, db_session, sample_user
):
    # После issue_tokens сессия должна быть в БД.
    tokens = await token_service.issue_tokens(sample_user.user_id, "device-1")

    assert tokens.access_token
    assert tokens.refresh_token

    dto = token_service.decode_refresh_token(tokens.refresh_token)
    assert dto.user_id == sample_user.user_id
    assert dto.device_id == "device-1"
    assert dto.exp - dto.iat == timedelta(seconds=settings.REFRESH_TOKEN_LIFETIME)

    stored = await TokenRepo(db_session).find_by_jti(dto.jti)
    assert stored is not None
    assert stored.jti == dto.jti
    assert stored.user_id == sample_user.user_id
    assert stored.device_id == "device-1"
    assert stored.family_created_at == dto.family_created_at

    access_payload = token_service.decode_access_token(tokens.access_token)
    assert access_payload["type"] == "access"
    assert access_payload["sub"] == str(sample_user.user_id)


async def test_issue_tokens_creates_unique_jti(token_service, sample_user):
    # Две сессии одного устройства не должны получить одинаковый jti.
    first = await token_service.issue_tokens(sample_user.user_id, "device-1")
    second = await token_service.issue_tokens(sample_user.user_id, "device-1")

    first_dto = token_service.decode_refresh_token(first.refresh_token)
    second_dto = token_service.decode_refresh_token(second.refresh_token)

    assert first_dto.jti != second_dto.jti


async def test_rotate_moves_head_of_family(token_service, db_session, sample_user):
    # Ротация двигает голову семьи: jti новый, family_id прежний.
    first = await token_service.issue_tokens(sample_user.user_id, "device-1")
    old_dto = token_service.decode_refresh_token(first.refresh_token)

    second = await token_service.rotate(old_dto)
    new_dto = token_service.decode_refresh_token(second.refresh_token)

    assert new_dto.jti != old_dto.jti
    assert new_dto.family_id == old_dto.family_id
    assert new_dto.user_id == old_dto.user_id
    assert new_dto.device_id == old_dto.device_id

    repo = TokenRepo(db_session)
    assert await repo.find_by_jti(old_dto.jti) is None
    assert await repo.find_by_jti(new_dto.jti) is not None

    # Повторный refresh со старым токеном — это replay: старого jti больше нет.
    with pytest.raises(TokenNotFound):
        await token_service.rotate(old_dto)


async def test_rotate_keeps_family_created_at(token_service, db_session, sample_user):
    # Ротация двигает голову, но время начала семьи остаётся прежним.
    first = await token_service.issue_tokens(sample_user.user_id, "device-1")
    dto = token_service.decode_refresh_token(first.refresh_token)

    tokens = await token_service.rotate(dto)
    new_dto = token_service.decode_refresh_token(tokens.refresh_token)

    assert new_dto.family_created_at == dto.family_created_at

    stored = await TokenRepo(db_session).find_by_jti(new_dto.jti)
    assert stored.family_created_at == dto.family_created_at


async def test_rotate_keeps_single_row(token_service, db_session, sample_user):
    # Главное свойство семьи: сколько бы раз токен ни ротировался,
    # строка в refresh_tokens остаётся одна.
    first = await token_service.issue_tokens(sample_user.user_id, "device-1")
    dto = token_service.decode_refresh_token(first.refresh_token)

    for _ in range(3):
        tokens = await token_service.rotate(dto)
        dto = token_service.decode_refresh_token(tokens.refresh_token)

    count = await db_session.scalar(
        select(func.count())
        .select_from(RefreshTokens)
        .where(RefreshTokens.user_id == sample_user.user_id)
    )

    assert count == 1
    assert await TokenRepo(db_session).find_by_jti(dto.jti) is not None


async def test_rotate_revoked_token(token_service, db_session, sample_user):
    # Отзываем сессию в БД — rotate должен упасть с TokenRevoked.
    tokens = await token_service.issue_tokens(sample_user.user_id, "device-1")
    dto = token_service.decode_refresh_token(tokens.refresh_token)

    await db_session.execute(
        update(RefreshTokens).where(RefreshTokens.jti == dto.jti).values(revoked=True)
    )
    await db_session.commit()

    with pytest.raises(TokenRevoked):
        await token_service.rotate(dto)


# --- revoke_token ----------------------------------------------------------


async def test_revoke_token_revokes_in_db(token_service, db_session, sample_user):
    # После revoke_token токен должен быть revoked в БД.
    tokens = await token_service.issue_tokens(sample_user.user_id, "device-1")
    dto = token_service.decode_refresh_token(tokens.refresh_token)

    await token_service.revoke_token(sample_user.user_id, dto.family_id)

    stored = await TokenRepo(db_session).find_by_jti(dto.jti)
    assert stored is not None
    assert stored.revoked is True
    assert stored.revoked_reason == "logout"
    assert stored.revoked_at is not None


async def test_revoke_token_twice_raises_not_found(token_service, sample_user):
    # Повторный отзыв того же токена — TokenNotFound.
    tokens = await token_service.issue_tokens(sample_user.user_id, "device-1")
    dto = token_service.decode_refresh_token(tokens.refresh_token)

    await token_service.revoke_token(sample_user.user_id, dto.family_id)

    with pytest.raises(TokenNotFound):
        await token_service.revoke_token(sample_user.user_id, dto.family_id)


async def test_revoke_token_wrong_family_raises_not_found(token_service, sample_user):
    # Несуществующий family_id — TokenNotFound.
    with pytest.raises(TokenNotFound):
        await token_service.revoke_token(sample_user.user_id, uuid4())


async def test_revoke_token_other_user_raises_not_found(
    token_service, db_session, sample_user
):
    # Чужой токен нельзя отозвать — TokenNotFound.
    other = make_user()
    db_session.add(other)
    await db_session.flush()

    tokens = await token_service.issue_tokens(other.user_id, "device-1")
    dto = token_service.decode_refresh_token(tokens.refresh_token)

    with pytest.raises(TokenNotFound):
        await token_service.revoke_token(sample_user.user_id, dto.family_id)


# --- revoke_all ------------------------------------------------------------


async def test_revoke_all_revokes_all_tokens(token_service, db_session, sample_user):
    # revoke_all отзывает все активные токены пользователя.
    t1 = await token_service.issue_tokens(sample_user.user_id, "device-1")
    t2 = await token_service.issue_tokens(sample_user.user_id, "device-2")
    dto1 = token_service.decode_refresh_token(t1.refresh_token)
    dto2 = token_service.decode_refresh_token(t2.refresh_token)

    await token_service.revoke_all(sample_user.user_id)

    repo = TokenRepo(db_session)
    assert (await repo.find_by_jti(dto1.jti)).revoked is True
    assert (await repo.find_by_jti(dto2.jti)).revoked is True


async def test_revoke_all_keeps_family(token_service, db_session, sample_user):
    # Токен с keep_family_id остаётся активным.
    t1 = await token_service.issue_tokens(sample_user.user_id, "device-1")
    t2 = await token_service.issue_tokens(sample_user.user_id, "device-2")
    dto1 = token_service.decode_refresh_token(t1.refresh_token)
    dto2 = token_service.decode_refresh_token(t2.refresh_token)

    await token_service.revoke_all(sample_user.user_id, keep_family_id=dto1.family_id)

    repo = TokenRepo(db_session)
    assert (await repo.find_by_jti(dto1.jti)).revoked is False
    assert (await repo.find_by_jti(dto2.jti)).revoked is True


async def test_revoke_all_nothing_to_revoke_raises(token_service, sample_user):
    # У пользователя нет токенов — TokenNotFound.
    with pytest.raises(TokenNotFound):
        await token_service.revoke_all(sample_user.user_id)


async def test_revoke_all_keeps_other_users_tokens(
    token_service, db_session, sample_user
):
    # revoke_all не трогает токены других пользователей.
    other = make_user()
    db_session.add(other)
    await db_session.flush()

    t1 = await token_service.issue_tokens(sample_user.user_id, "device-1")
    t2 = await token_service.issue_tokens(other.user_id, "device-2")
    dto1 = token_service.decode_refresh_token(t1.refresh_token)
    dto2 = token_service.decode_refresh_token(t2.refresh_token)

    await token_service.revoke_all(sample_user.user_id)

    repo = TokenRepo(db_session)
    assert (await repo.find_by_jti(dto1.jti)).revoked is True
    assert (await repo.find_by_jti(dto2.jti)).revoked is False


# --- list_active_refresh_tokens --------------------------------------------


async def test_list_active_refresh_tokens_empty(token_service, sample_user):
    # У пользователя ещё нет сессий — отдаём пустой список.
    assert await token_service.list_active_refresh_tokens(sample_user.user_id) == []


async def test_list_active_refresh_tokens_returns_only_active(
    token_service, db_session, sample_user
):
    # Проверяем весь путь: сервис -> репозиторий -> реальный SQL.
    now = datetime.now(timezone.utc)
    repo = TokenRepo(db_session)

    active = make_token(
        user_id=sample_user.user_id,
        iat=now - timedelta(minutes=2),
        exp=now + timedelta(days=1),
        device_id="active-device",
    )
    revoked = make_token(
        user_id=sample_user.user_id,
        iat=now - timedelta(minutes=3),
        exp=now + timedelta(days=1),
        device_id="revoked-device",
        revoked=True,
    )
    expired = make_token(
        user_id=sample_user.user_id,
        iat=now - timedelta(minutes=4),
        exp=now - timedelta(minutes=1),
        device_id="expired-device",
    )

    other_user = make_user()
    db_session.add(other_user)
    await db_session.flush()
    other = make_token(
        user_id=other_user.user_id,
        exp=now + timedelta(days=1),
        device_id="other-device",
    )

    for token in (active, revoked, expired, other):
        await repo.add(token)

    result = await token_service.list_active_refresh_tokens(sample_user.user_id)

    assert [token.jti for token in result] == [active.jti]
    assert result[0].device_id == "active-device"


async def test_list_active_refresh_tokens_orders_newest_first(
    token_service, db_session, sample_user
):
    # Порядок задаёт SQL, а не порядок вставки.
    now = datetime.now(timezone.utc)
    repo = TokenRepo(db_session)

    oldest = make_token(
        user_id=sample_user.user_id,
        iat=now - timedelta(minutes=3),
        exp=now + timedelta(days=1),
    )
    newest = make_token(
        user_id=sample_user.user_id,
        iat=now - timedelta(minutes=1),
        exp=now + timedelta(days=1),
    )
    middle = make_token(
        user_id=sample_user.user_id,
        iat=now - timedelta(minutes=2),
        exp=now + timedelta(days=1),
    )

    for token in (oldest, newest, middle):
        await repo.add(token)

    result = await token_service.list_active_refresh_tokens(sample_user.user_id)

    assert [token.jti for token in result] == [
        newest.jti,
        middle.jti,
        oldest.jti,
    ]


async def test_list_active_refresh_tokens_includes_issued_session(
    token_service, sample_user
):
    # issue_tokens пишет сессию в БД, поэтому она сразу видна в списке.
    tokens = await token_service.issue_tokens(sample_user.user_id, "device-1")
    dto = token_service.decode_refresh_token(tokens.refresh_token)

    result = await token_service.list_active_refresh_tokens(sample_user.user_id)

    assert dto.jti in [token.jti for token in result]


async def test_list_active_refresh_tokens_propagates_db_error(
    token_service, db_session, sample_user
):
    # Ошибка SELECT должна дойти до вызывающего кода как DBError.
    sync_engine = db_session.get_bind().engine

    def fail_on_select(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            raise OperationalError("SELECT", parameters, Exception("db is down"))

    event.listen(sync_engine, "before_cursor_execute", fail_on_select)
    try:
        with pytest.raises(DBError):
            await token_service.list_active_refresh_tokens(sample_user.user_id)
    finally:
        event.remove(sync_engine, "before_cursor_execute", fail_on_select)


async def test_decode_expired_refresh_token_raises(token_service, sample_user):
    # Настоящий PyJWT: срок вышел минуту назад.
    now = datetime.now(timezone.utc)
    token = JWTOperations(settings.JWT_SECRET, "HS256").create(
        {
            "sub": str(sample_user.user_id),
            "jti": str(uuid4()),
            "family_id": str(uuid4()),
            "family_created_at": int(now.timestamp()),
            "iat": now - timedelta(minutes=2),
            "exp": now - timedelta(minutes=1),
            "device_id": "device-1",
            "type": "refresh",
        }
    )

    with pytest.raises(TokenExpired):
        token_service.decode_refresh_token(token)


async def test_decode_invalid_token_raises(token_service):
    # Даже не JWT — наружу должна уйти доменная ошибка.
    with pytest.raises(TokenInvalid):
        token_service.decode_access_token("not-a-jwt")


async def test_decode_refresh_token_rejects_access_type(token_service, sample_user):
    # Access-токен нельзя использовать как refresh.
    now = datetime.now(timezone.utc)
    token = JWTOperations(settings.JWT_SECRET, "HS256").create(
        {
            "sub": str(sample_user.user_id),
            "iat": now,
            "exp": now + timedelta(minutes=5),
            "type": "access",
        }
    )

    with pytest.raises(TokenTypeIncorrect):
        token_service.decode_refresh_token(token)


async def test_decode_refresh_token_rejects_malformed_claims(
    token_service, sample_user
):
    # Подпись настоящая, но sub не UUID: это неверный токен, а не 500.
    now = datetime.now(timezone.utc)
    token = JWTOperations(settings.JWT_SECRET, "HS256").create(
        {
            "sub": "not-a-uuid",
            "jti": str(uuid4()),
            "family_id": str(uuid4()),
            "family_created_at": int(now.timestamp()),
            "iat": now,
            "exp": now + timedelta(minutes=5),
            "device_id": "device-1",
            "type": "refresh",
        }
    )

    with pytest.raises(TokenInvalid):
        token_service.decode_refresh_token(token)
