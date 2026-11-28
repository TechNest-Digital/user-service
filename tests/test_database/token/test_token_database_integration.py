from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import DBIntegrityError
from app.database.models import RefreshTokens
from app.database.repositories.token import TokenRepo
from app.schemas.session import RefreshTokenDTO
from tests.factories import make_token, make_user

# Интеграция TokenRepo с настоящим Postgres. Сессия живёт в транзакции,
# которая откатывается после теста, поэтому данные не остаются в базе.
pytestmark = [pytest.mark.integration]


@pytest.fixture
def token_repo(db_session: AsyncSession) -> TokenRepo:
    return TokenRepo(db_session)


async def _add_token(token_repo: TokenRepo, **kwargs) -> RefreshTokenDTO:
    # add делает flush, поэтому строка сразу видна запросу в этой же транзакции.
    token = make_token(**kwargs)
    await token_repo.add(token)
    return token


async def test_token_repo_add_and_find(token_repo, db_token):
    # Кладём токен и читаем его обратно. Сравниваем DTO целиком:
    # так поймаем потерю любого поля, а не только jti/user_id.
    await token_repo.add(db_token)

    found_token = await token_repo.find_by_jti(db_token.jti)

    assert found_token == db_token


async def test_token_repo_find_by_jti_miss(token_repo):
    # Неизвестный jti — это не ошибка, просто None.
    found_token = await token_repo.find_by_jti(uuid4())

    assert found_token is None


async def test_token_repo_delete_by_jti_success(token_repo, db_token):
    # Удаление существующего токена возвращает True и реально убирает строку.
    await token_repo.add(db_token)

    deleted = await token_repo.delete_by_jti(db_token.jti)

    assert deleted is True
    assert await token_repo.find_by_jti(db_token.jti) is None


async def test_token_repo_delete_by_jti_not_found(token_repo):
    # Удаление того, чего нет, — False (rowcount == 0), без исключения.
    deleted = await token_repo.delete_by_jti(uuid4())

    assert deleted is False


# --- rotate_jti --------------------------------------------------------------


async def test_rotate_jti_updates_row_in_place(token_repo, db_session, sample_user):
    # Ротация меняет jti, iat и exp у существующей строки,
    # а не удаляет её и вставляет новую.
    old = await _add_token(token_repo, user_id=sample_user.user_id)
    new_jti = uuid4()
    new_iat = datetime.now(timezone.utc)
    new_exp = new_iat + timedelta(days=7)

    rotated = await token_repo.rotate_jti(old.jti, new_jti, new_iat, new_exp)

    assert rotated is True
    assert await token_repo.find_by_jti(old.jti) is None

    updated = await token_repo.find_by_jti(new_jti)
    assert updated is not None
    assert updated.jti == new_jti
    assert updated.iat == new_iat
    assert updated.exp == new_exp

    # Строка та же: количество сессий пользователя не выросло.
    count = await db_session.scalar(
        select(func.count())
        .select_from(RefreshTokens)
        .where(RefreshTokens.user_id == sample_user.user_id)
    )
    assert count == 1


async def test_rotate_jti_keeps_family_and_device(token_repo, sample_user):
    # Голова семьи сдвинулась, но сама семья и устройство не изменились.
    old = await _add_token(
        token_repo,
        user_id=sample_user.user_id,
        device_id="pixel-9",
    )
    new_jti = uuid4()
    now = datetime.now(timezone.utc)

    await token_repo.rotate_jti(old.jti, new_jti, now, now + timedelta(days=1))

    updated = await token_repo.find_by_jti(new_jti)
    assert updated.family_id == old.family_id
    assert updated.user_id == old.user_id
    assert updated.device_id == "pixel-9"
    assert updated.revoked is False


async def test_rotate_jti_unknown_jti_returns_false(token_repo):
    # Неизвестный jti — это False (rowcount == 0), без исключения.
    now = datetime.now(timezone.utc)

    rotated = await token_repo.rotate_jti(
        uuid4(),
        uuid4(),
        now,
        now + timedelta(days=1),
    )

    assert rotated is False


async def test_rotate_jti_revoked_token_returns_false(token_repo, sample_user):
    # Отозванную сессию не оживляем: строка остаётся на старом jti.
    old = await _add_token(
        token_repo,
        user_id=sample_user.user_id,
        revoked=True,
    )
    new_jti = uuid4()
    now = datetime.now(timezone.utc)

    rotated = await token_repo.rotate_jti(
        old.jti,
        new_jti,
        now,
        now + timedelta(days=1),
    )

    assert rotated is False
    assert await token_repo.find_by_jti(old.jti) is not None
    assert await token_repo.find_by_jti(new_jti) is None


async def test_rotate_jti_expired_token_returns_false(token_repo, sample_user):
    # Просроченную сессию тоже не двигаем, даже если revoked=False.
    now = datetime.now(timezone.utc)
    old = await _add_token(
        token_repo,
        user_id=sample_user.user_id,
        iat=now - timedelta(days=2),
        exp=now - timedelta(days=1),
    )
    new_jti = uuid4()

    rotated = await token_repo.rotate_jti(
        old.jti,
        new_jti,
        now,
        now + timedelta(days=1),
    )

    assert rotated is False
    assert await token_repo.find_by_jti(old.jti) is not None
    assert await token_repo.find_by_jti(new_jti) is None


async def test_rotate_jti_touches_only_target_row(token_repo, sample_user):
    # У пользователя две сессии: ротация одной не должна двигать вторую.
    target = await _add_token(
        token_repo,
        user_id=sample_user.user_id,
        device_id="one",
    )
    other = await _add_token(
        token_repo,
        user_id=sample_user.user_id,
        device_id="two",
    )
    new_jti = uuid4()
    now = datetime.now(timezone.utc)

    await token_repo.rotate_jti(target.jti, new_jti, now, now + timedelta(days=1))

    assert await token_repo.find_by_jti(other.jti) == other
    assert await token_repo.find_by_jti(new_jti) is not None


async def test_family_id_is_unique(token_repo, sample_user):
    # У семьи может быть только одна строка — текущая голова.
    # Повторный INSERT с тем же family_id должен упасть на уникальном индексе.
    family_id = uuid4()
    await _add_token(
        token_repo,
        user_id=sample_user.user_id,
        family_id=family_id,
    )

    with pytest.raises(DBIntegrityError):
        await _add_token(
            token_repo,
            user_id=sample_user.user_id,
            family_id=family_id,
            jti=uuid4(),
        )


async def test_find_active_tokens_empty(token_repo, sample_user):
    # У пользователя нет сессий: это пустой список, а не None.
    assert await token_repo.find_active_tokens(sample_user.user_id) == []


async def test_find_active_tokens_returns_only_active(
    token_repo, db_session, sample_user
):
    # В выборку попадает только живая сессия: revoked и expired отсекаются.
    now = datetime.now(timezone.utc)

    active = await _add_token(
        token_repo,
        user_id=sample_user.user_id,
        iat=now - timedelta(minutes=2),
        exp=now + timedelta(days=1),
        device_id="active-device",
    )
    await _add_token(
        token_repo,
        user_id=sample_user.user_id,
        iat=now - timedelta(minutes=3),
        exp=now + timedelta(days=1),
        device_id="revoked-device",
        revoked=True,
    )
    await _add_token(
        token_repo,
        user_id=sample_user.user_id,
        iat=now - timedelta(minutes=4),
        exp=now - timedelta(minutes=1),
        device_id="expired-device",
    )

    other_user = make_user()
    db_session.add(other_user)
    await db_session.flush()
    await _add_token(
        token_repo,
        user_id=other_user.user_id,
        exp=now + timedelta(days=1),
        device_id="other-device",
    )

    result = await token_repo.find_active_tokens(sample_user.user_id)

    assert [token.jti for token in result] == [active.jti]
    assert result[0].device_id == "active-device"


async def test_find_active_tokens_excludes_revoked(token_repo, sample_user):
    # Отозванная сессия не должна попадать в активные, даже если срок не вышел.
    now = datetime.now(timezone.utc)
    await _add_token(
        token_repo,
        user_id=sample_user.user_id,
        exp=now + timedelta(days=1),
        revoked=True,
    )

    assert await token_repo.find_active_tokens(sample_user.user_id) == []


async def test_find_active_tokens_excludes_expired(token_repo, sample_user):
    # Просроченная сессия неактивна, даже если revoked=False.
    now = datetime.now(timezone.utc)
    await _add_token(
        token_repo,
        user_id=sample_user.user_id,
        exp=now - timedelta(seconds=1),
    )

    assert await token_repo.find_active_tokens(sample_user.user_id) == []


async def test_find_active_tokens_excludes_other_users(
    token_repo, db_session, sample_user
):
    # Чужие сессии не должны утекать в список текущего пользователя.
    other_user = make_user()
    db_session.add(other_user)
    await db_session.flush()

    now = datetime.now(timezone.utc)
    await _add_token(
        token_repo,
        user_id=other_user.user_id,
        exp=now + timedelta(days=1),
    )

    assert await token_repo.find_active_tokens(sample_user.user_id) == []


async def test_find_active_tokens_orders_newest_first(token_repo, sample_user):
    # Список сессий показываем от новых к старым, независимо от порядка вставки.
    now = datetime.now(timezone.utc)

    oldest = await _add_token(
        token_repo,
        user_id=sample_user.user_id,
        iat=now - timedelta(minutes=3),
        exp=now + timedelta(days=1),
    )
    newest = await _add_token(
        token_repo,
        user_id=sample_user.user_id,
        iat=now - timedelta(minutes=1),
        exp=now + timedelta(days=1),
    )
    middle = await _add_token(
        token_repo,
        user_id=sample_user.user_id,
        iat=now - timedelta(minutes=2),
        exp=now + timedelta(days=1),
    )

    result = await token_repo.find_active_tokens(sample_user.user_id)

    assert [token.jti for token in result] == [
        newest.jti,
        middle.jti,
        oldest.jti,
    ]


async def test_find_active_tokens_returns_full_dto(token_repo, sample_user):
    # Проверяем, что репозиторий не теряет поля при сборке DTO.
    now = datetime.now(timezone.utc)
    token = await _add_token(
        token_repo,
        user_id=sample_user.user_id,
        iat=now - timedelta(minutes=1),
        exp=now + timedelta(hours=1),
        device_id="pixel-9",
    )

    result = await token_repo.find_active_tokens(sample_user.user_id)

    assert result == [token]
    assert result[0].revoked is False
