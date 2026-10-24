import asyncio

import redis.asyncio as redis

from app.config import settings
from app.utils.logger import logger

_redis: redis.Redis | None = None


async def get_redis() -> redis.Redis:
    global _redis

    if _redis is None:
        _redis = redis.Redis(
            host=settings.REDIS_HOST,
            port=6379,
            decode_responses=True,
        )

    return _redis


async def wait_for_redis(timeout_secs=30):
    start = asyncio.get_event_loop().time()
    while True:
        try:
            await (await get_redis()).ping()
            logger.info("✅ Redis is ready")
            return
        except Exception as e:
            if asyncio.get_event_loop().time() - start > timeout_secs:
                raise RuntimeError("Redis not ready after 30 seconds") from e

            logger.info("Waiting for Redis...")
            await asyncio.sleep(1)


async def close_redis() -> None:
    global _redis
    if _redis is not None:
        await _redis.close()
        _redis = None
        logger.info("🛑 Redis connection closed")
