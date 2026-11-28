from uuid import UUID


def refresh_token_key(user_id: str | UUID, family_id: str | UUID) -> str:
    return f"token:refresh:{user_id}:{family_id}"


def user_key(user_id: str | UUID) -> str:
    return f"user:{str(user_id).lower()}"
