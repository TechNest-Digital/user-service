from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from app.database.models import Users
from app.schemas.session import RefreshTokenDTO


def make_user(
    *,
    user_id: UUID | None = None,
    phone: str | None = None,
    name: str = "Test User",
    password_hash: str = "x",
) -> Users:
    """Строка users для integration-тестов."""
    # Телефон по умолчанию уникальный: иначе два теста могут столкнуться
    # на unique constraint, и падение будет выглядеть случайным.
    return Users(
        user_id=user_id or uuid4(),
        phone=phone or f"+{uuid4().int}",
        name=name,
        password_hash=password_hash,
    )


def make_token(
    *,
    user_id: UUID | None = None,
    jti: UUID | None = None,
    family_id: UUID | None = None,
    family_created_at: datetime | None = None,
    iat: datetime | None = None,
    exp: datetime | None = None,
    device_id: str | None = "device_123",
    revoked: bool = False,
) -> RefreshTokenDTO:
    """RefreshTokenDTO с реальными датами и уникальными идентификаторами."""
    # По умолчанию токен живой: выпущен сейчас, живёт 30 дней.
    # Для просроченного сценария достаточно передать exp в прошлом.
    now = datetime.now(timezone.utc)
    return RefreshTokenDTO(
        user_id=user_id or uuid4(),
        jti=jti or uuid4(),
        family_id=family_id or uuid4(),
        family_created_at=(
            family_created_at if family_created_at is not None else now
        ),
        iat=iat if iat is not None else now,
        exp=exp if exp is not None else now + timedelta(days=30),
        device_id=device_id,
        revoked=revoked,
    )
