# Twiggy Genie — Backend Quickstart

FastAPI Commerce API, pure deterministic safety guardrails, lazy order lifecycle simulator, and remote Streamable HTTP MCP server (`/mcp`).

## Requirements
- Python 3.12+
- `uv`
- Docker (for local test Postgres) or Supabase Postgres

## Local Setup

```bash
cd backend
cp .env.example .env      # fill DATABASE_URL, DATABASE_URL_DIRECT, JWT_SECRET
uv sync --all-groups
docker compose up -d      # local Postgres on port 5433
uv run alembic upgrade head
uv run python -m scripts.audit_data
uv run python -m scripts.seed
uv run python -m scripts.setup_agent_db
uv run uvicorn app.main:app --reload
```

## Checks & Tests

```bash
uv run ruff check app scripts evals tests
uv run mypy app scripts evals tests
uv run pytest -v
```

## Order Safety Rules & LLM Defaults

- **High-value confirmation (`HIGH_VALUE_PAISE=200000`):** Centrally configured application limit (strictly `> ₹2,000`; not user-editable). Independent of each user's soft preferred budget warning.
- **Max quantity per item (`MAX_QTY_PER_LINE=15`):** Centrally configured per-item cap (`1–15` allowed; `> 15` rejected with `QTY_LIMIT_EXCEEDED`, never truncated or split).
- **LLM provider priority (`LLM_PROVIDER_ORDER=gemini,openrouter,groq`):**
  1. `GEMINI_API_KEY` → `gemini/gemini-3.5-flash-lite` (primary)
  2. `OPENROUTER_API_KEY` → `openrouter/google/gemini-3.5-flash-lite` (first fallback)
  3. `GROQ_API_KEY` → `groq/qwen/qwen3.8-27b` (second fallback)
- **Retry & cooldown:** `LLM_TRANSIENT_RETRIES=1` (retries `429`/timeout/`5xx` once; never retries `400`/`401`/`404`/content-policy), `LLM_COOLDOWN_SECONDS=30`, cascading `Router` fallbacks bounded by `max_fallbacks`. The Router is cached per configuration, so cooldown state survives across turns.
- **Retrieval bounds:** `limit` (max `120`, default `20`) and `offset` on `GET /api/restaurants` / `search_restaurants`; `max_dishes_per_restaurant` (default `5`, max `50`); optional `limit`/`offset` on the menu endpoint (omit `limit` for the full menu). Safety filtering always runs before pagination.
- **Chat rate limits:** `CHAT_RATE_LIMIT` (`60/minute`) for `POST /api/chat` and `CHAT_SUGGESTIONS_RATE_LIMIT` (`120/minute`) for `/api/chat/suggestions`, both per account and independent; `MCP_RATE_LIMIT` (`120/minute`) per user. 429 responses carry `Retry-After` and `X-RateLimit-*`.
- **Mapping, geocoding & routed ETA:** `GEOAPIFY_API_KEY` powers `GET /api/maps/search`, `/api/maps/reverse` and the delivery ETA (`dish prep + routed travel duration + ETA_HANDLING_BUFFER_MINUTES=5`). Without a key, address search falls back to the key-free Photon geocoder and ETA uses `ROUTING_FALLBACK_SPEED_KMH=20` over the straight-line distance. Routing is Redis-cached, deduplicated per request, and capped at `ROUTING_MAX_REQUESTS_PER_SECOND=5` / `ROUTING_DAILY_CREDIT_BUDGET=3000` (Geoapify free tier).
- **Independent provider verification (from `backend/`):**
  `uv run pytest tests/unit/test_llm_failover.py tests/unit/test_agent_config.py -q`

## Live Smoke Test, Adversarial `/mcp` Suite & M6 Evals

With the server running on `http://localhost:8000`:

```bash
uv run python -m scripts.smoke_test --base-url http://localhost:8000 --token <mcp_jwt>
uv run python -m evals.adversarial_test --base-url http://localhost:8000
uv run python -m evals.run_evals --limit 25
```

## Docker Build (from repo root)

```bash
docker build -f backend/Dockerfile -t twiggy-genie-api .
```

See [docs/MCP_TOOLS.md](docs/MCP_TOOLS.md) for the 9 MCP tools and client configuration (MCP Inspector, Claude Desktop, Cursor).
