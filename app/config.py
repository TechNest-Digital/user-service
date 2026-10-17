
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    POSTGRES_SERVER: str
    POSTGRES_USER: str
    POSTGRES_PASSWORD: str
    DATABASE: str
    JWT_SECRET: str
    JWT_LIFETIME: int
    REDIS_HOST: str


settings = Settings()
