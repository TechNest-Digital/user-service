from uuid import UUID

def user_key(user_id: str | UUID) -> str:
    return f"user:{str(user_id).lower()}"
