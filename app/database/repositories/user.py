from sqlalchemy import select

from app.database.models import Users
from app.database.repositories.base import RepoBase
from app.schemas.user import UserDTO


class UserRepo(RepoBase):
    _table = Users

    async def add(self, user: UserDTO) -> None:
        await self._save(
            Users(
                user_id=user.user_id,
                name=user.name,
                password_hash=user.password_hash, 
                phone=user.phone,
                email=user.email,
                kyc_status=user.kyc_status,
                avatar=user.avatar,
                status=user.status
            )
        )

    async def find_by_phone(self, phone: str) -> Users | None:
        return await self._one(select(Users).where(Users.phone == phone))

    async def find_by_email(self, email: str) -> Users | None:
        return await self._one(select(Users).where(Users.email == email))
