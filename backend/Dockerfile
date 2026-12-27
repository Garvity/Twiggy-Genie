# Twiggy Genie Backend — Render Docker Image (build with dockerContext: repo root)
#
# Runtime environment variables injected by Render (NEVER hardcode secrets here):
#   Required:
#     DATABASE_URL                  - Supabase transaction pooler URL (:6543)
#     DATABASE_URL_DIRECT           - Supabase session pooler URL (:5432, Alembic/LangGraph/Mem0)
#     JWT_SECRET                    - HS256 signing secret (generateValue: true in render.yaml)
#     PUBLIC_BASE_URL               - Deployed backend HTTPS URL
#     WEB_ORIGIN                    - Allowed frontend CORS origin (Vercel HTTPS URL)
#     FIREBASE_SERVICE_ACCOUNT_JSON - Firebase Admin service account JSON string
#   Required for Genie AI (at least one LLM key; default order: gemini,openrouter,groq):
#     GEMINI_API_KEY, OPENROUTER_API_KEY, GROQ_API_KEY
#     LLM_PROVIDER_ORDER, LLM_TIMEOUT_SECONDS, LLM_TRANSIENT_RETRIES, LLM_COOLDOWN_SECONDS
#     GEMINI_MODEL, OPENROUTER_MODEL, GROQ_MODEL
#   Core app & safety limits (defaults defined in app/core/config.py):
#     APP_ENV, EVAL_ENABLED, EVAL_RATE_LIMIT, ENFORCE_OPEN_HOURS, SIM_SPEED
#     HIGH_VALUE_PAISE, MAX_QTY_PER_LINE, MAX_QTY_PER_CART, CONFIRM_TTL_SECONDS, CART_STALE_HOURS
#   Optional integrations (graceful degradation when unset):
#     JINA_EMBEDDINGS_API_KEY, JINA_EMBED_MODEL, JINA_EMBED_BASE_URL, MEM0_COLLECTION_NAME, MEM0_EMBEDDING_DIMS
#     UPSTASH_REDIS_REST_URL, UPSTASH_REDIS_REST_TOKEN
#     CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY, CLOUDINARY_API_SECRET
#     WEATHER_API_KEY
#     LOGFIRE_TOKEN, LOGFIRE_CAPTURE_CONTENT, LOGFIRE_SERVICE_NAME
#   Render-provided:
#     PORT (injected automatically by Render; defaults to 8000 locally)

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/backend/.venv/bin:$PATH"

WORKDIR /app

RUN pip install --no-cache-dir uv

COPY backend/pyproject.toml backend/uv.lock /app/backend/
WORKDIR /app/backend
RUN uv sync --frozen --no-dev --no-install-project

COPY backend/alembic.ini /app/backend/alembic.ini
COPY backend/alembic /app/backend/alembic
COPY backend/app /app/backend/app
COPY backend/scripts /app/backend/scripts
COPY backend/evals /app/backend/evals
COPY data /app/data

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; port = os.environ.get('PORT', '8000'); urllib.request.urlopen(f'http://127.0.0.1:{port}/healthz', timeout=3)"]

# Use `exec` so SIGTERM from Render reaches uvicorn directly for graceful shutdown.
CMD ["sh", "-c", "alembic upgrade head && python -m scripts.seed && python -m scripts.setup_agent_db && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
