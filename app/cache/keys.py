from uuid import UUID


def refresh_token_key(user_id: str, jti: str, device_id: str | None) -> str:
    return f"token:refresh:{user_id}:{jti}:{device_id or ''}"  # 🔹 заменяем None на ''


def user_key(user_id: str | UUID) -> str:
    return f"user:{str(user_id).lower()}"
