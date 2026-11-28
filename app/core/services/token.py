from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from jwt import ExpiredSignatureError, InvalidTokenError
from pydantic import ValidationError

from app.core.exceptions import (
    TokenExpired,
    TokenInvalid,
    TokenNotFound,
    TokenRevoked,
    TokenTypeIncorrect,
)
from app.schemas.session import RefreshTokenDTO, TokensDTO
from app.utils.logger import logger


class TokenService:
    """Жизненный цикл токенов: выпуск, разбор и одноразовая ротация."""

    def __init__(self, cache, repo, jwt, refresh_lifetime: int, access_lifetime: int):
        self._cache = cache
        self._repo = repo
        self._jwt = jwt
        self._refresh_lifetime = refresh_lifetime
        self._access_lifetime = access_lifetime

    # --- public: issue -----------------------------------------------------

    async def issue_tokens(self, user_id: UUID, device_id: str | None) -> TokensDTO:
        """Выпустить новую пару токенов и сохранить refresh-сессию."""
        dto = self._build_refresh_dto(user_id, device_id)

        await self._repo.add(dto)
        await self._repo.commit()  # БД фиксируем раньше кэша: она источник истины
        await self._cache.add(dto)  # кэш может отстать — это допустимо

        return TokensDTO(
            access_token=self._encode_access(user_id),
            refresh_token=self._encode_refresh(dto),
        )

    # --- public: rotate ----------------------------------------------------

    async def rotate(self, old_token: RefreshTokenDTO) -> TokensDTO:
        log = logger.bind(layer='core', entity='token', action='rotate')

        # Новая голова семьи: новый jti, новый iat/exp. family_id не трогаем.
        new_dto = self._build_refresh_dto(
            old_token.user_id,
            old_token.device_id,
            old_token.family_id,
            old_token.family_created_at,
        )

        # Токены подписываем заранее: если encode упадёт, БД ещё не тронута.
        new_access = self._encode_access(new_dto.user_id)
        new_refresh = self._encode_refresh(new_dto)

        # Один атомарный UPDATE. rowcount == 0 — строку уже отозвали
        # или jti больше нет (кто-то успел ротировать раньше).
        rotated = await self._repo.rotate_jti(
            old_jti=old_token.jti,
            new_jti=new_dto.jti,
            iat=new_dto.iat,
            exp=new_dto.exp,
        )

        if not rotated:
            stored = await self._get_refresh_token(old_token)
            if stored.revoked:
                log.warning('failed', reason='token_revoked', jti=old_token.jti)
                raise TokenRevoked()
        # Старый ключ убираем до commit: если Redis упал, UPDATE откатится.
        await self._cache.delete(old_token, ignore=False)
        await self._repo.commit()
        # Новый ключ пишем после commit: БД — источник истины.
        await self._cache.add(new_dto)

        log.debug('ok', jti=new_dto.jti)
        return TokensDTO(access_token=new_access, refresh_token=new_refresh)

    # --- public: get ----------------------------------------------------
    async def list_active_refresh_tokens(self, user_id: UUID) -> list[RefreshTokenDTO]:
        return await self._repo.find_active_tokens(user_id)

    # --- public: revoke ----------------------------------------------------
    async def revoke_token(
        self, token_dto: RefreshTokenDTO, family_id: UUID
    ) -> None:
        pass

    async def revoke_tokens(
        self, token_dto: RefreshTokenDTO, family_ids: list[UUID]
    ) -> None:
        pass

    # --- public: decode ----------------------------------------------------

    def decode_access_token(self, token: str) -> dict:
        return self._decode(token, "access")

    def decode_refresh_token(self, token: str) -> RefreshTokenDTO:
        payload = self._decode(token, "refresh")

        try:
            return RefreshTokenDTO.model_validate(payload)
        except ValidationError as e:
            # Подпись валидна, но sub/jti не того формата.
            # Это неверный токен (401), а не ошибка сервера (500).
            logger.bind(layer="core", entity="token", action="decode").warning(
                "failed", reason="malformed_claims"
            )
            raise TokenInvalid() from e

    # --- private: decode ---------------------------------------------------

    def _decode(self, token: str, expected_type: str) -> dict:
        # Все ошибки PyJWT переводим в доменные: handlers отдадут 401.
        log = logger.bind(layer="core", entity="token", action="decode")

        try:
            payload = self._jwt.decode(token)
        except ExpiredSignatureError:
            log.warning("failed", reason="token_expired")
            raise TokenExpired()
        except InvalidTokenError:
            log.warning("failed", reason="token_invalid")
            raise TokenInvalid()
        if payload.get("type") != expected_type:
            log.warning("failed", reason="incorrect_type", user_id=payload.get("sub"))
            raise TokenTypeIncorrect()

        return payload

    # --- private: build / encode -------------------------------------------

    def _build_refresh_dto(
        self,
        user_id: UUID,
        device_id: str | None,
        family_id: UUID | None = None,
        family_created_at: datetime | None = None,
    ) -> RefreshTokenDTO:
        # jti — текущая голова семьи. При ротации он меняется, семейство — нет.
        # Логин создаёт новую семью, ротация передаёт существующую.
        now = datetime.now(timezone.utc)

        return RefreshTokenDTO(
            user_id=user_id,
            jti=uuid4(),
            iat=now,
            exp=now + timedelta(seconds=self._refresh_lifetime),
            device_id=device_id,
            family_id=family_id or uuid4(),
            family_created_at=(family_created_at or now).replace(microsecond=0),
        )

    def _encode_access(self, user_id: UUID) -> str:
        # Короткоживущий токен: только sub, iat, exp и type.
        now = datetime.now(timezone.utc)
        return self._jwt.create(
            {
                "sub": str(user_id),
                "iat": now,
                "exp": now + timedelta(seconds=self._access_lifetime),
                "type": "access",
            }
        )

    def _encode_refresh(self, dto: RefreshTokenDTO) -> str:
        # sub = user_id; RefreshTokenDTO читает его через validation_alias.
        # PyJWT сам переводит в timestamp только exp/iat/nbf, остальные
        # datetime-claim'ы пришлось бы конвертировать вручную.
        return self._jwt.create(
            {
                "sub": str(dto.user_id),
                "iat": dto.iat,
                "exp": dto.exp,
                "jti": str(dto.jti),
                "family_id": str(dto.family_id),
                "family_created_at": int(dto.family_created_at.timestamp()),
                "device_id": dto.device_id,
                "type": "refresh",
            }
        )

    # --- private: storage --------------------------------------------------

    async def _get_refresh_token(self, token_dto: RefreshTokenDTO) -> RefreshTokenDTO:
        # Быстрый путь — кэш. Он может хранить устаревший revoked,
        # поэтому при любом отзыве (logout) запись из кэша нужно удалять.
        token = await self._cache.get(token_dto)
        if token and token.jti == token_dto.jti:
            return token

        token = await self._repo.find_by_jti(token_dto.jti)
        if not token:
            logger.bind(layer='core', entity='token', action='find').warning(
                'failed', reason='token_not_found', jti=token_dto.jti
            )
            raise TokenNotFound()

        return token
