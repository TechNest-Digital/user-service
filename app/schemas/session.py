from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from pydantic.aliases import AliasChoices


class AccessTokenResponse(BaseModel):
    access_token: str


class RefreshTokenDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: UUID = Field(validation_alias=AliasChoices("sub", "user_id"))
    jti: UUID
    iat: datetime
    exp: datetime
    device_id: str | None = None
    revoked: bool = False
    family_id: UUID
    family_created_at: datetime


class TokensDTO(BaseModel):
    model_config = ConfigDict(frozen=True)

    access_token: str
    refresh_token: str


class SessionResponse(BaseModel):
    session_id: UUID  # это family_id
    device_id: str | None
    created_at: datetime  # это iat
    expires_at: datetime  # это exp
    is_current: bool = False
