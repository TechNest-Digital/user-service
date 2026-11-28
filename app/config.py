from pydantic_settings import BaseSettings
from pydantic_settings.main import SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")
    POSTGRES_SERVER: str
    POSTGRES_USER: str
    POSTGRES_PASSWORD: str
    POSTGRES_DB: str
    POSTGRES_PORT: str
    JWT_SECRET: str
    REFRESH_TOKEN_LIFETIME: int
    ACCESS_TOKEN_LIFETIME: int
    REDIS_HOST: str
    PROD_MODE: bool


settings = Settings()
