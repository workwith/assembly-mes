from functools import lru_cache

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str
    cookie_secure: bool = True
    s3_endpoint: str | None = None
    s3_access_key: str | None = None
    s3_secret_key: str | None = None
    s3_bucket: str = "mes-bom"
    s3_region: str = "us-east-1"


@lru_cache
def settings() -> Settings:
    return Settings()
