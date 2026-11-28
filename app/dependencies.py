# app/dependencies.py

from fastapi import Depends, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.cache.client import get_redis
from app.cache.token_cache import AbstractTokenCache, TokenCache

# from app.cache.user_cache import AbstractUserCache, UserCache
from app.config import settings
from app.core.exceptions import TokenNotFound
from app.core.services.token import TokenService
from app.core.usecases.session import SessionUseCase
from app.database.db import get_db
from app.database.repositories.token import TokenRepo
from app.database.repositories.user import UserRepo
from app.schemas.session import RefreshTokenDTO
from app.utils.jwt import JWTOperations


# --- database ---
def get_user_repo(db: AsyncSession = Depends(get_db)) -> UserRepo:
    return UserRepo(db)


def get_token_repo(db: AsyncSession = Depends(get_db)) -> TokenRepo:
    return TokenRepo(db)


# --- cache ---
async def get_token_cache() -> AbstractTokenCache:
    return TokenCache(await get_redis(), settings.REFRESH_TOKEN_LIFETIME)


# async def get_user_cache() -> AbstractUserCache:
#    return UserCache(await get_redis())


# --- utils ---
def get_jwt_utility() -> JWTOperations:
    return JWTOperations(settings.JWT_SECRET, algorithm='HS256')


# --- services ---
def get_token_service(
    repo: TokenRepo = Depends(get_token_repo),
    cache: AbstractTokenCache = Depends(get_token_cache),
    jwt_ops: JWTOperations = Depends(get_jwt_utility),
) -> TokenService:
    return TokenService(
        cache,
        repo,
        jwt_ops,
        settings.REFRESH_TOKEN_LIFETIME,
        settings.ACCESS_TOKEN_LIFETIME,
    )


# --- usecases ---
def get_session_usecase(
    token_service: TokenService = Depends(get_token_service),
) -> SessionUseCase:
    return SessionUseCase(token_service)


# --- cookie ---
REFRESH_COOKIE = "refresh_token"


def set_refresh_token_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE,
        value=token,
        httponly=True,
        secure=settings.PROD_MODE,
        max_age=settings.REFRESH_TOKEN_LIFETIME,
        samesite="strict",
    )


def delete_refresh_token_cookie(response: Response):
    response.delete_cookie(REFRESH_COOKIE)


# --- auth ---
bearer = HTTPBearer(auto_error=False)


def get_access_token_payload(
    auth: HTTPAuthorizationCredentials | None = Depends(bearer),
    token_service: TokenService = Depends(get_token_service),
) -> dict:
    if auth is None:
        raise TokenNotFound()
    return token_service.decode_access_token(auth.credentials)


def get_refresh_token_dto(
    request: Request,
    token_service: TokenService = Depends(get_token_service),
) -> RefreshTokenDTO:
    token = request.cookies.get(REFRESH_COOKIE)
    if not token:
        raise TokenNotFound()
    return token_service.decode_refresh_token(token)
