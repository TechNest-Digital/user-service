from typing import Any, Protocol, Type

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio.session import AsyncSession

from app.core.exceptions import DBError, DBIntegrityError
from app.database.db import Base
from app.utils.hashes import hash_info_for_logs
from app.utils.logger import logger


class RepoAbstract(Protocol):
    async def add(self, model: Base) -> None: ...

    async def find(
        self,
        field: str,
        value: Any,
    ) -> Base | None: ...

    async def find_all(self, field: str, value: Any) -> list[Base]: ...

    async def delete(self, field: str, value: Any) -> None: ...


class Repo:
    def __init__(self, db: AsyncSession, table: Type[Base]) -> None:
        self._db = db
        self._table = table

    async def add(self, model: Base) -> None:
        log = logger.bind(
            layer='db',
            table=self._table.__name__,
            action='add',
        )

        try:
            self._db.add(model)
            await self._db.commit()

            log.debug('success')

        except IntegrityError:
            await self._db.rollback()
            log.error('integrity_error')
            raise DBIntegrityError()

        except Exception as e:
            await self._db.rollback()
            log.exception('unexpected_error')
            raise DBError() from e

    async def find(
        self,
        field: str,
        value: Any,
    ) -> Base | None:
        """Find a single row by a unique field (PK or unique column).

        Raises DBError if multiple rows match — for non-unique fields use find_all.
        """
        column = getattr(self._table, field)
        log = logger.bind(
            layer='db',
            table=self._table.__name__,
            action='find',
            search_by=hash_info_for_logs(str(value)),
        )

        try:
            stmt = select(self._table).where(column == value)
            result = await self._db.execute(stmt)

            result = result.scalar_one_or_none()

            log.debug('hit' if result else 'miss')

            return result

        except Exception as e:
            log.exception('unexpected_error')
            raise DBError() from e

    async def find_all(self, field: str, value: Any) -> list[Base]:
        log = logger.bind(
            layer='db',
            table=self._table.__name__,
            action='find_all',
            find_by=hash_info_for_logs(str(value)),
        )
        column = getattr(self._table, field)
        try:
            result = await self._db.execute(select(self._table).where(column == value))

            objects = result.scalars().all()

            if objects:
                log.debug('hit', count=len(objects))
            else:
                log.debug('miss', count=0)

            return objects

        except Exception as e:
            log.exception('unexpected_error')
            raise DBError() from e

    async def delete(self, field: str, value: Any) -> None:
        log = logger.bind(
            layer='db',
            table=self._table.__name__,
            action='delete',
            delete_by=hash_info_for_logs(str(value)),
        )
        column = getattr(self._table, field)
        try:
            await self._db.execute(delete(self._table).where(column == value))
            await self._db.commit()

            log.debug('success')

        except Exception as e:
            await self._db.rollback()
            log.exception('unexpected_error')
            raise DBError() from e
