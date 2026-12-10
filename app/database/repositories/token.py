from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, func, select, update

from app.database.models import RefreshTokens
from app.database.repositories.base import RepoBase
from app.schemas.session import RefreshTokenDTO


class TokenRepo(RepoBase):
    _table = RefreshTokens

    async def add(self, token: RefreshTokenDTO) -> None:
        await self._save(
            RefreshTokens(
                user_id=token.user_id,
                jti=token.jti,
                iat=token.iat,
                exp=token.exp,
                device_id=token.device_id,
                revoked=token.revoked,
                family_id=token.family_id,
                family_created_at=token.family_created_at,
            )
        )

    async def rotate_jti(
        self,
        old_jti: UUID,
        new_jti: UUID,
        iat: datetime,
        exp: datetime,
    ) -> bool:
        result = await self._execute(
            update(RefreshTokens)
            .where(
                RefreshTokens.jti == old_jti,
                RefreshTokens.revoked.is_(False),
                RefreshTokens.exp > func.now(),
            )
            .values(jti=new_jti, iat=iat, exp=exp),
            action='rotate',
        )
        return result.rowcount > 0

    async def find_by_jti(self, jti: UUID) -> RefreshTokenDTO | None:
        row = await self._one(select(RefreshTokens).where(RefreshTokens.jti == jti))
        return RefreshTokenDTO.model_validate(row) if row else None

    async def find_active(self, user_id: UUID) -> list[RefreshTokenDTO]:
        rows = await self._all(
            select(RefreshTokens)
            .where(
                RefreshTokens.user_id == user_id,
                RefreshTokens.revoked.is_(False),
                RefreshTokens.exp > func.now(),
            )
            .order_by(RefreshTokens.iat.desc())
        )
        return [RefreshTokenDTO.model_validate(row) for row in rows]

    async def delete_by_jti(self, jti: UUID) -> bool:
        result = await self._execute(
            delete(RefreshTokens).where(RefreshTokens.jti == jti),
            action='delete',
        )
        return result.rowcount > 0

    async def revoke_single(
        self, user_id: UUID, family_id: UUID, reason: str = 'logout'
    ) -> bool:
        result = await self._execute(
            update(RefreshTokens)
            .where(
                RefreshTokens.family_id == family_id,
                RefreshTokens.user_id == user_id,
                RefreshTokens.revoked.is_(False),
            )
            .values(
                revoked=True,
                revoked_at=func.now(),
                revoked_reason=reason,
            ),
            action='revoke',
        )
        return result.rowcount > 0

    async def revoke_by_user_id(
        self, user_id: UUID, keep_family_id: UUID | None = None
    ) -> int:
        result = await self._execute(
            update(RefreshTokens)
            .where(RefreshTokens.user_id == user_id)
            .where(RefreshTokens.family_id != keep_family_id)
            .where(RefreshTokens.revoked.is_(False))
            .values(revoked=True, revoked_at=func.now(), revoked_reason='logout'),
            action='revoke_by_user_id',
        )
        return result.rowcount
