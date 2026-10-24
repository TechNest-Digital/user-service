from typing import Protocol

from app.cache.base import safe_cache
from app.cache.keys import refresh_token_key
from app.utils.logger import logger
from app.schemas.auth import RefreshTokenCacheDTO


class AbstractTokenCache(Protocol):
    async def add(self, data: RefreshTokenCacheDTO, ttl: int = 2592000) -> bool | None: ...
    async def get(self, data: RefreshTokenCacheDTO) -> RefreshTokenCacheDTO | None: ...
    async def get_all(self, user_id: str) -> list: ...
    async def delete(self, data: RefreshTokenCacheDTO) -> bool | None: ...


class TokenCache:
    def __init__(self, redis_client) -> None:
        self._redis = redis_client
    async def add(self, data: RefreshTokenCacheDTO, ttl: int = 2592000) -> bool | None:
        log = logger.bind(
            layer='cache',
            entity='token',
            action='add',
            user_id=data.user_id,
            jti=data.jti,
            device_id=data.device_id,
        )

        async def _op() -> bool:
            key = refresh_token_key(data.user_id, data.jti, data.device_id)
            await self._redis.set(key, data.model_dump_json(), ex=ttl)
            log.debug('successfully')
            return True
        return await safe_cache(_op, log=log)

    async def get(self, data: RefreshTokenCacheDTO) -> RefreshTokenCacheDTO | None :
        log = logger.bind(
            layer='cache',
            entity='token',
            action='get',
            user_id=data.user_id,
            jti=data.jti,
            device_id=data.device_id,
        )

        async def _op():
          
            key = refresh_token_key(data.user_id, data.jti, data.device_id)
            raw = await self._redis.get(key)
            if not raw:
                log.debug('miss')
                return None
            log.debug('hit')
            return RefreshTokenCacheDTO.model_validate_json(raw)

        return await safe_cache(_op, log=log)

    async def get_all(self, user_id: str) -> list:
        log = logger.bind(layer='cache', entity='token', action='scan', user_id=user_id)

        async def _op():
            cursor = 0
            pattern = f"token:refresh:{user_id}:*"
            result = []

            while True:
                cursor, keys = await self._redis.scan(cursor=cursor, match=pattern, count=100)
                if keys:
                    values = await self._redis.mget(keys)
                    for v in values:
                        if v:
                            result.append(RefreshTokenCacheDTO.model_validate_json(v))
                if cursor == 0:
                    break
            log.debug('successfully', count=len(result))
            return result

        return await safe_cache(_op, fallback= [], log=log)

    async def delete(self, data: RefreshTokenCacheDTO, ignore: bool = True) -> bool | None:
        log = logger.bind(
            layer='cache',
            entity='token',
            action='delete',
            user_id=data.user_id,
            jti=data.jti,
            device_id=data.device_id,
        )

        async def _op() -> bool:
            key = refresh_token_key(data.user_id, data.jti, data.device_id)
            await self._redis.delete(key)
            log.debug('successfully')
            return True
        return await safe_cache(_op, log=log, ignore = ignore)
