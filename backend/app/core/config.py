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
    mcp_token_ttl_seconds: int = 86400
    mcp_token_rate_limit: str = "20/minute"
    mcp_rate_limit: str = "120/minute"
    # Per-user budgets for the Genie chat stream and its follow-up suggestion chips.
    chat_rate_limit: str = "60/minute"
    chat_suggestions_rate_limit: str = "120/minute"
    eval_enabled: bool = True
    eval_rate_limit: str = "30/minute"

    # --- firebase auth (optional at startup so unit tests & CI boot without secrets) ---
    firebase_credentials_path: str = ""
    firebase_service_account_json: str = ""

    # --- ordering rules ---
    confirm_ttl_seconds: int = 300
    cart_stale_hours: int = 24
    high_value_paise: int = 200_000
    max_qty_per_line: int = 15
    max_qty_per_cart: int = 50
    # Maximum number of simultaneously active (not delivered/cancelled) orders per user.
    max_active_orders: int = 3
    enforce_open_hours: bool = False
    # Buffer added on top of prep + travel time for hand-off between kitchen and rider.
    eta_handling_buffer_minutes: int = 5
    sim_speed: float = 1.0

    # --- cloudinary (optional at startup; used for restaurant & dish images) ---
    cloudinary_cloud_name: str = ""
    cloudinary_api_key: str = ""
    cloudinary_api_secret: str = ""

    # --- LiteLLM multi-provider chat & memory extraction (Gemini, OpenRouter, Groq) ---
    llm_provider_order: str = "gemini,openrouter,groq"
    llm_timeout_seconds: float = 20.0
    llm_transient_retries: int = 1
    llm_cooldown_seconds: int = 30
    groq_api_key: str = ""
    groq_model: str = "groq/qwen/qwen3.8-27b"
    openrouter_api_key: str = ""
    openrouter_model: str = "openrouter/google/gemini-3.5-flash-lite"
    gemini_api_key: str = ""
    gemini_model: str = "gemini/gemini-3.5-flash-lite"
    ai_max_tokens: int = 2048
    ai_temperature: float = 0.0

    # --- Jina AI (embeddings only) ---
    jina_embeddings_api_key: str = ""
    jina_embed_model: str = "jina-embeddings-v3"
    jina_embed_base_url: str = "https://api.jina.ai/v1"

    # --- long-term memory (open-source Mem0 + pgvector + Postgres history) ---
    mem0_collection_name: str = "twiggy_memories"
    mem0_embedding_dims: int = 1024

    # --- Upstash Redis (optional at startup; read-through cache, rate limits, cart origin) ---
    upstash_redis_rest_url: str = ""
    upstash_redis_rest_token: str = ""
    redis_cache_ttl_seconds: int = 300

    # --- Background order tracking (Celery + Redis-compatible broker; opt-in) ---
    celery_broker_url: str = ""
    celery_result_backend: str = ""
    # Explicit opt-in switch: Celery stays disabled unless CELERY_ENABLED=true, even when a
    # broker URL is present. Nothing is ever enqueued until a worker is actually deployed.
    celery_enabled: bool = False
    order_tracking_interval_seconds: int = 15

    # --- Voice STT/TTS (reuses existing GROQ_API_KEY & GEMINI_API_KEY; zero audio storage) ---
    voice_stt_provider_order: str = "groq,gemini"
    voice_stt_groq_model: str = "whisper-large-v3-turbo"
    voice_stt_gemini_model: str = ""
    voice_max_audio_bytes: int = 10 * 1024 * 1024
    voice_timeout_seconds: float = 25.0
    voice_tts_provider: str = "browser"
    voice_tts_gemini_model: str = "gemini-2.5-flash-preview-tts"
    voice_tts_gemini_voice: str = "Kore"

    # --- Group ordering ---
    group_order_ttl_minutes: int = 120

    # --- Mapping & routing (Geoapify: backend geocoding/routing, browser tiles) ---
    # GEOAPIFY_API_KEY is server-only and never sent to the browser. The frontend uses a
    # separate, origin-restricted NEXT_PUBLIC_GEOAPIFY_API_KEY for map tiles only.
    geoapify_api_key: str = ""
    geoapify_base_url: str = "https://api.geoapify.com"
    # Key-free Photon (OSM) fallback so address search works without a Geoapify key.
    geocoder_fallback_enabled: bool = True
    geocode_timeout_seconds: float = 3.0
    geocode_cache_ttl_seconds: int = 86400
    routing_enabled: bool = True
    routing_timeout_seconds: float = 2.0
    routing_cache_ttl_seconds: int = 21600
    routing_max_restaurants_per_request: int = 12
    # Geoapify free tier: 5 requests/second and 3,000 credits/day (1 credit per route).
    routing_max_requests_per_second: int = 5
    routing_daily_credit_budget: int = 3000
    # Used only when routing is unavailable: straight-line km at a conservative
    # urban speed, so browsing still shows an ETA instead of failing.
    routing_fallback_speed_kmh: float = 20.0

    # --- WeatherAPI.com context (backend-only key; never exposed to frontend) ---
    weather_api_key: str = ""
    weather_api_base_url: str = "https://api.weatherapi.com/v1"
    weather_cache_ttl_seconds: int = 900
    weather_timeout_seconds: float = 5.0

    # --- Pydantic Logfire observability (optional; metadata-only by default) ---
    logfire_enabled: bool = True
    logfire_send_to_logfire: str = "if-token-present"
    logfire_token: str = ""
    logfire_service_name: str = "twiggy-genie-backend"
    logfire_service_version: str = "0.1.0"
    logfire_environment: str = ""
    logfire_capture_content: bool = False
    logfire_console_enabled: bool = False
    logfire_slow_request_ms: float = 1000.0
    logfire_slow_query_ms: float = 200.0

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
    def effective_mcp_url(self) -> str:
        """Streamable HTTP URL used by the LangGraph agent to call Twiggy MCP tools."""
        return (self.mcp_url or f"{self.public_base_url.rstrip('/')}/mcp").rstrip("/")

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.web_origin.split(",") if origin.strip()]

    @property
    def celery_active(self) -> bool:
        """True only when Celery is explicitly enabled AND a broker URL is configured."""
        return bool(self.celery_enabled) and bool(self.celery_broker_url.strip())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]


settings = get_settings()
