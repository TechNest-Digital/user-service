import uuid
from datetime import datetime
from enum import Enum

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.db import Base


class KYCStatus(str, Enum):
    NOT_VERIFIED = "not_verified"
    PENDING = "pending"
    VERIFIED = "verified"


class UserStatus(str, Enum):
    ACTIVE = "active"
    BLOCKED = "blocked"
    SUSPENDED = "suspended"


class Users(Base):
    __tablename__ = "users"
    __table_args__ = {'extend_existing': True}

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    email: Mapped[str] = mapped_column(String, nullable=True, unique=True, index=True)
    name: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    avatar: Mapped[str] = mapped_column(String, nullable=True, server_default='')
    phone: Mapped[str] = mapped_column(String, nullable=True, unique=True, index=True)
    kyc_status: Mapped[str] = mapped_column(
        String(50), nullable=False, server_default=KYCStatus.NOT_VERIFIED.value
    )
    status: Mapped[str] = mapped_column(
        String(50), nullable=False, server_default=UserStatus.ACTIVE.value
    )
    refresh_tokens: Mapped[list["RefreshTokens"]] = relationship(
        "RefreshTokens", back_populates="user", cascade="all, delete-orphan"
    )


class RefreshTokens(Base):
    __tablename__ = "refresh_tokens"
    __table_args__ = (
        Index('ix_refresh_user_jti', 'user_id', 'jti'),
        {'extend_existing': True},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.user_id"), nullable=False
    )
    jti: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False
    )
    iat: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    exp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    device_id: Mapped[str] = mapped_column(String(255), nullable=True)
    user: Mapped[Users] = relationship("Users", back_populates="refresh_tokens")
