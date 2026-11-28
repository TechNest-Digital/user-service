from uuid import UUID

from app.core.services.token import TokenService
from app.schemas.session import RefreshTokenDTO, SessionResponse, TokensDTO
from app.utils.logger import logger


class SessionUseCase:
    def __init__(self, token_service: TokenService) -> None:
        self._token_service = token_service

    async def refresh(self, token_dto: RefreshTokenDTO) -> TokensDTO:
        log = logger.bind(layer='core')

        with logger.contextualize(usecase='session', step='refresh'):
            tokens = await self._token_service.rotate(token_dto)
            log.debug('ok')
            return tokens

    async def list_sessions(self, token_dto: RefreshTokenDTO) -> list[SessionResponse]:
        log = logger.bind(layer='core')
        with logger.contextualize(usecase='session', step='list_sessions'):
            tokens = await self._token_service.list_active_refresh_tokens(
                token_dto.user_id
            )
            log.debug('ok')
            return [
                SessionResponse(
                    session_id=s.family_id,
                    device_id=s.device_id,
                    created_at=s.family_created_at,
                    expires_at=s.exp,
                    is_current=s.family_id == token_dto.family_id,
                )
                for s in tokens
            ]

    async def logout_by_id(self, token_dto: RefreshTokenDTO, family_id: UUID) -> None:
        with logger.contextualize(usecase='session', step='logout_by_id'):
            return await self._token_service.revoke_token(token_dto, family_id)

    async def logout_all(
        self,
        token_dto: RefreshTokenDTO,
        keep_family_id: UUID | None = None,
    ) -> None: ...
        #with logger.contextualize(usecase='session', step='logout_by_id'):
            #return await self._token_service.revoke_tokens(token_dto, clear_family_ids)
            