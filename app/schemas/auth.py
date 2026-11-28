from uuid import UUID


from pydantic import BaseModel, Field


class CheckUserRequest(BaseModel):
    phone: str = Field(..., example="+79991234567")


class VerifyCodeRequest(BaseModel):
    verification_id: UUID
    code: str = Field(..., max_length=6)


class LoginRequest(BaseModel):
    verification_id: UUID
    password: str = Field(..., min_length=8, max_length=30)
    device_id: str

class RegistrationRequest(BaseModel):
    verification_id: UUID
    name: str = Field(..., min_length=3)
    password: str = Field(..., min_length=6)
    device_id: str
