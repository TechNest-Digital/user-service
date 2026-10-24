from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CheckUserRequest(BaseModel):
    phone: str = Field(..., example="+79991234567")


class VerifyCodeRequest(BaseModel):
    verification_id: UUID
    code: str = Field(..., max_length=6)


class LoginRequest(BaseModel):
    verification_id: UUID
    password: str = Field(..., min_length=6)


class RegistrationRequest(BaseModel):
    verification_id: UUID
    name: str = Field(..., min_length=3)
    password: str = Field(..., min_length=6)


class RefreshTokenCacheDTO(BaseModel):
    model_config = ConfigDict(populate_by_name=True, from_attributes=True)

    user_id: str
    jti: str
    iat: datetime
    exp: datetime
    role: str | None = None
    device_id: str | None = None
    revoked: bool | None = False


class UserCacheDTO(BaseModel):
    model_config = ConfigDict(populate_by_name=True, from_attributes=True)

    user_id: str
    email: str | None = None
    name: str
    avatar: str | None = ""
    phone: str | None = None
    kyc_status: str = "not_verified"
    status: str = "active"
    created_at: datetime | None = None
