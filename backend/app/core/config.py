"""Typed application configuration loaded from environment variables / .env."""

from functools import lru_cache

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- required: database & JWT ---
    # Prefer DATABASE_URL (pooler, :6543); accept legacy SUPABASE_DATABASE_URL during transition.
    database_url: str = Field(
        validation_alias=AliasChoices("DATABASE_URL", "SUPABASE_DATABASE_URL")
    )
    database_url_direct: str = ""
    jwt_secret: str

    # --- app ---
    app_env: str = "local"
    public_base_url: str = "http://localhost:8000"
    mcp_url: str = ""
    web_origin: str = "http://localhost:3000"
    log_level: str = "INFO"
    default_tz: str = "Asia/Kolkata"

    # --- auth and limits ---
    jwt_ttl_seconds: int = 86400
    eval_enabled: bool = True
    eval_token_ttl_seconds: int = 3600
    eval_rate_limit: str = "60/minute"
    mcp_rate_limit: str = "120/minute"

    # --- firebase auth (optional at startup so unit tests & CI boot without secrets) ---
    firebase_credentials_path: str = ""
    firebase_service_account_json: str = ""

    # --- ordering rules ---
    confirm_ttl_seconds: int = 300
    high_value_paise: int = 200_000
    max_qty_per_line: int = 20
    max_qty_per_cart: int = 50
    enforce_open_hours: bool = False
    travel_min_per_km: int = 3
    travel_base_min: int = 5
    sim_speed: float = 1.0

    # --- cloudinary (optional at startup; used for restaurant & dish images) ---
    cloudinary_cloud_name: str = ""
    cloudinary_api_key: str = ""
    cloudinary_api_secret: str = ""

    # --- Cloudflare AI Gateway (primary LLM chat & memory extraction) ---
    cloudflare_account_id: str = ""
    cloudflare_gateway_id: str = "twiggy-genie"
    cloudflare_api_token: str = ""
    cloudflare_model_alias: str = "custom/twiggy-genie"
    ai_max_tokens: int = 2048
    ai_temperature: float = 0.0

    # --- Gemini direct fallback (LLM chat & extraction only) ---
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"

    # --- Jina AI (embeddings only) ---
    jina_embeddings_api_key: str = ""
    jina_embed_model: str = "jina-embeddings-v3"
    jina_embed_base_url: str = "https://api.jina.ai/v1"

    # --- long-term memory (open-source Mem0 + pgvector + Postgres history) ---
    mem0_collection_name: str = "twiggy_memories"
    mem0_embedding_dims: int = 1024

    @property
    def direct_database_url(self) -> str:
        """Direct/session DB URL for Alembic migrations; falls back to database_url."""
        return self.database_url_direct or self.database_url

    @property
    def agent_database_url(self) -> str:
        """psycopg v3 connection string for LangGraph PostgresSaver and Mem0 pgvector."""
        raw = self.direct_database_url
        for prefix in ("postgresql+asyncpg://", "postgres+asyncpg://", "postgresql+psycopg://"):
            if raw.startswith(prefix):
                return "postgresql://" + raw[len(prefix) :]
        if raw.startswith("postgres://"):
            return "postgresql://" + raw[len("postgres://") :]
        return raw

    @property
    def cloudflare_compat_base_url(self) -> str:
        """Cloudflare AI Gateway OpenAI-compatible base URL."""
        if not self.cloudflare_account_id or not self.cloudflare_gateway_id:
            return ""
        return (
            f"https://gateway.ai.cloudflare.com/v1/"
            f"{self.cloudflare_account_id}/{self.cloudflare_gateway_id}/compat"
        )

    @property
    def effective_mcp_url(self) -> str:
        """Streamable HTTP URL used by the LangGraph agent to call Twiggy MCP tools."""
        return (self.mcp_url or f"{self.public_base_url.rstrip('/')}/mcp").rstrip("/")

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.web_origin.split(",") if origin.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]


settings = get_settings()
