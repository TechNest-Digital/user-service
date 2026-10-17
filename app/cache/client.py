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

        # Check Redis availability
        for i in range(10):
            try:
                await _redis.ping()
                logger.info("✅ Redis connected successfully")
                break
            except Exception:
                logger.warning(f"🔄 Redis unavailable ({i + 1}/10), waiting...")
                await asyncio.sleep(0.5)
        else:
            raise RuntimeError("Redis is unavailable after 10 attempts")

    return _redis


async def close_redis() -> None:
    global _redis
    if _redis is not None:
        await _redis.close()
        _redis = None
        logger.info("🛑 Redis connection closed")