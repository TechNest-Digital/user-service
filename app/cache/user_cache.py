from typing import Protocol

from app.cache.base import safe_cache
from app.cache.keys import user_key
from app.schemas.auth import UserCacheDTO
from app.utils.logger import logger


class AbstractUserCache(Protocol):
    async def add(self, data: UserCacheDTO, ttl: int = 86400) -> bool | None: ...
    async def get(self, user_id: str) -> UserCacheDTO | None: ...
    async def delete(self, user_id: str, ignore: bool = True) -> bool | None: ...


class UserCache:
    def __init__(self, redis_client) -> None:
        self._redis = redis_client

    async def add(self, data: UserCacheDTO, ttl: int = 86400) -> bool | None:
        log = logger.bind(
            layer='cache',
            entity='user',
            action='add',
            user_id=data.user_id,
        )

        async def _op() -> bool:
            key = user_key(data.user_id)
            await self._redis.set(key, data.model_dump_json(), ex=ttl)
            log.debug('successfully')
            return True

        return await safe_cache(_op, log=log)

    async def get(self, user_id: str) -> UserCacheDTO | None:
        log = logger.bind(
            layer='cache',
            entity='user',
            action='get',
            user_id=user_id,
        )

        async def _op():
            key = user_key(user_id)
            raw = await self._redis.get(key)
            if not raw:
                log.debug('miss')
                return None
            log.debug('hit')
            return UserCacheDTO.model_validate_json(raw)

        return await safe_cache(_op, log=log)

    async def delete(self, user_id: str, ignore: bool = True) -> bool | None:
        log = logger.bind(
            layer='cache',
            entity='user',
            action='delete',
            user_id=user_id,
        )

        async def _op():
            key = user_key(user_id)
            await self._redis.delete(key)
            log.debug('successfully')
            return True

        return await safe_cache(_op, log=log, ignore=ignore)
