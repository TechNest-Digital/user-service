from uuid import UUID

from fastapi import APIRouter, Depends, Response

from app.dependencies import (
    get_refresh_token_dto,
    get_session_usecase,
    set_refresh_token_cookie,
)
from app.schemas.session import (
    AccessTokenResponse,
    RefreshTokenDTO,
    SessionResponse,
)

router = APIRouter(prefix="/sessions", tags=["sessions"])


@router.post("/refresh", status_code=200, response_model=AccessTokenResponse)
async def refresh_session(
    response: Response,
    refresh_token_dto: RefreshTokenDTO = Depends(get_refresh_token_dto),
    session_usecase=Depends(get_session_usecase),
):
    tokens = await session_usecase.refresh(refresh_token_dto)

    set_refresh_token_cookie(response, tokens.refresh_token)
    return AccessTokenResponse(access_token=tokens.access_token)


@router.get("", response_model=list[SessionResponse])
async def list_sessions(
    refresh_token_dto: RefreshTokenDTO = Depends(get_refresh_token_dto),
    session_usecase=Depends(get_session_usecase),
):
    return await session_usecase.list_sessions(refresh_token_dto)


@router.delete("/current", status_code=204)
async def logout_current(
    refresh_token_dto: RefreshTokenDTO = Depends(get_refresh_token_dto),
    session_usecase=Depends(get_session_usecase),
):
    return await session_usecase.logout_by_id(
        refresh_token_dto, refresh_token_dto.family_id
    )


@router.delete("/all", status_code=204)
async def logout_all(
    refresh_token_dto: RefreshTokenDTO = Depends(get_refresh_token_dto),
    session_usecase=Depends(get_session_usecase),
):
    return await session_usecase.logout_all(refresh_token_dto)



@router.delete("/others", status_code=204)
async def logout_others(
    refresh_token_dto: RefreshTokenDTO = Depends(get_refresh_token_dto),
    session_usecase=Depends(get_session_usecase),
):
    return await session_usecase.logout_all(refresh_token_dto, refresh_token_dto.family_id)



@router.delete("/{session_id}", status_code=204)
async def logout_by_id(
    session_id: UUID,
    refresh_token_dto: RefreshTokenDTO = Depends(get_refresh_token_dto),
    session_usecase=Depends(get_session_usecase),
):
    return await session_usecase.logout_by_id(refresh_token_dto, session_id)
