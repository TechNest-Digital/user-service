from typing import Protocol

from app.cache.base import safe_cache
from app.cache.keys import refresh_token_key
from app.schemas.session import  RefreshTokenDTO
from app.utils.logger import logger


class AbstractTokenCache(Protocol):
    async def add(
        self, data: RefreshTokenDTO
    ) -> bool | None: ...
    async def get(self, data: RefreshTokenDTO) -> RefreshTokenDTO | None: ...
    async def get_all(self, user_id: str) -> list: ...
    async def delete(self, data: RefreshTokenDTO) -> bool | None: ...
    async def delete_list(self, data: list[RefreshTokenDTO]) -> bool | None: ...


class TokenCache:
    def __init__(self, redis_client, ttl) -> None:
        self._redis = redis_client
        self._ttl = ttl
    async def add(self, data: RefreshTokenDTO) -> bool | None:
        log = logger.bind(
            layer='cache',
            entity='token',
            action='add',
            user_id=data.user_id,
            family_id=data.family_id,
            device_id=data.device_id,
        )

        async def _op() -> bool:
            key = refresh_token_key(data.user_id, data.family_id)
            await self._redis.set(key, data.model_dump_json(), ex=self._ttl)
            log.debug('successfully')
            return True

        return await safe_cache(_op, log=log)

    async def get(self, data: RefreshTokenDTO) -> RefreshTokenDTO | None:
        log = logger.bind(
            layer='cache',
            entity='token',
            action='get',
            user_id=data.user_id,
            family_id=data.family_id,
            device_id=data.device_id,
        )

        async def _op():

            key = refresh_token_key(data.user_id, data.family_id)
            raw = await self._redis.get(key)
            if not raw:
                log.debug('miss')
                return None
            log.debug('hit')
            return RefreshTokenDTO.model_validate_json(raw)

        return await safe_cache(_op, log=log)

    async def get_all(self, user_id: str) -> list:
        log = logger.bind(layer='cache', entity='token', action='scan', user_id=user_id)

        async def _op():
            cursor = 0
            pattern = f"token:refresh:{user_id}:*"
            result = []

            while True:
                cursor, keys = await self._redis.scan(
                    cursor=cursor, match=pattern, count=100
                )
                if keys:
                    values = await self._redis.mget(keys)
                    for v in values:
                        if v:
                            result.append(RefreshTokenDTO.model_validate_json(v))
                if cursor == 0:
                    break
            log.debug('successfully', count=len(result))
            return result

        return await safe_cache(_op, fallback=[], log=log)

    async def delete(
        self, data: RefreshTokenDTO, ignore: bool = True
    ) -> bool | None:
        log = logger.bind(
            layer='cache',
            entity='token',
            action='delete',
            user_id=data.user_id,
            family_id=data.family_id,
            device_id=data.device_id,
        )
        
        async def _op() -> bool:
            key = refresh_token_key(data.user_id, data.family_id)
            await self._redis.delete(key)
            log.debug('successfully')
            return True

        return await safe_cache(_op, log=log, ignore=ignore)

    async def delete_list(
        self, data: list[RefreshTokenDTO], ignore: bool = True
    ) -> bool | None:
        log = logger.bind(
            layer='cache',
            entity='token',
            action='delete_list',
            count=len(data),
            # Все токены в пакете принадлежат одному пользователю,
            # поэтому для поиска в логах достаточно первого.
            user_id=data[0].user_id if data else None,
        )

        async def _op() -> bool:
            if not data:
                log.debug('empty_batch')
                return True
            keys = [refresh_token_key(d.user_id, d.family_id) for d in data]
            await self._redis.delete(*keys)
            log.debug('successfully')
            return True

        return await safe_cache(_op, log=log, ignore=ignore)
