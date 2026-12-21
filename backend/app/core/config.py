
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Supabase PostgreSQL
    supabase_database_url: str

    # JWT Authentication
    jwt_secret: str

    # Cloudinary
    cloudinary_cloud_name: str
    cloudinary_api_key: str
    cloudinary_api_secret: str

    # Cloudflare AI Gateway
    cloudflare_account_id: str
    cloudflare_gateway_id: str = "twiggy-genie"
    cloudflare_api_token: str
    cloudflare_model_alias: str = "custom/twiggy-genie"

    # AI Generation Settings
    ai_max_tokens: int = 2048
    ai_temperature: float = 0.7


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
