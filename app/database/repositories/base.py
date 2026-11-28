from sqlalchemy import Result
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import DBError, DBIntegrityError
from app.database.db import Base
from app.utils.logger import logger


class RepoBase:
    _table: type[Base]

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def _save(self, model: Base) -> None:
        log = logger.bind(layer='db', table=self._table.__name__, action='add')
        self._db.add(model)
        try:
            await self._db.flush()
        except IntegrityError as e:
            await self._db.rollback()
            log.error('failed', reason='integrity_error')
            raise DBIntegrityError() from e
        except Exception as e:
            await self._db.rollback()
            log.exception('failed', reason='db_error')
            raise DBError() from e

    async def _execute(self, stmt, *, action: str) -> Result:
        log = logger.bind(layer='db', table=self._table.__name__, action=action)
        try:
            return await self._db.execute(stmt)
        except IntegrityError as e:
            await self._db.rollback()
            log.error('failed', reason='integrity_error')
            raise DBIntegrityError() from e
        except Exception as e:
            await self._db.rollback()
            log.exception('failed', reason='db_error')
            raise DBError() from e

    async def _one(self, stmt) -> Base | None:
        result = await self._execute(stmt, action='find')
        return result.scalar_one_or_none()

    async def _all(self, stmt) -> list[Base]:
        result = await self._execute(stmt, action='find')
        return list(result.scalars().all())

    async def commit(self) -> None:
        log = logger.bind(layer="db", table=self._table.__name__, action="commit")
        try:
            await self._db.commit()
        except Exception as e:
            await self._db.rollback()
            log.exception('failed', reason='db_error')
            raise DBError() from e
