from collections.abc import Awaitable, Callable
from typing import TypeVar

from redis import RedisError

from app.core.exceptions import CacheConnectionError, CacheError, CacheOperationError

T = TypeVar("T")


async def safe_cache(
    op: Callable[..., Awaitable[T]],
    *args,
    log,
    fallback: T | None = None,
    ignore: bool = True,

) -> T | None:
    try:
        return await op(*args)
    except (ConnectionError, TimeoutError):
        log.exception("connection_failed", ignore=ignore)
        if not ignore:
            raise CacheConnectionError()
    except RedisError:
        log.exception("operation_failed", ignore=ignore)
        if not ignore:
            raise CacheOperationError()
    except Exception:
        log.exception("unknown_error", ignore=ignore)
        if not ignore:
            raise CacheError()
    return fallback
