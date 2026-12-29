# Twiggy Genie — Technology Stack

This document records the technologies **actually present and used** in the current repository, verified directly against `frontend/package.json`, `backend/pyproject.toml`, installed `.venv` versions, and live source imports.

Legend: **Direct** = declared in `package.json` or `pyproject.toml`; **Transitive** = pulled in by a direct dependency and used at runtime or imported; **Dev** = development/testing/CI only; **Optional** = degrades gracefully when credentials are absent; **Configured / Unimported** = declared or present in repo without runtime callers.

---

## 1. Frontend (`frontend/`)

| Area | Technology | Version | Type | Usage & Where |
|---|---|---|---|---|
| Framework & Rendering | Next.js (App Router, Turbopack, `cacheComponents: true`, `partialPrefetching: true`) | `16.5.3` | Direct (Prod) | Multi-route web app (`frontend/app/`): `/`, `/auth`, `/onboarding`, `/browse`, `/restaurants/[id]`, `/genie`, `/cart`, `/group/[token]`, `/orders`, `/orders/[id]`, `/profile`, `/connect` |
| UI Runtime | React / React DOM | `19.3.1` | Direct (Prod) | Component rendering; client/server boundaries (`react-dom` is required runtime peer, no direct imports) |
| Language | TypeScript | `^5` | Direct (Dev) | Static typing across `app/`, `components/`, `lib/`; `tsc --noEmit` check |
| Styling & Design System | Tailwind CSS + `@tailwindcss/turbopack` | `4.3.3` | Direct (Dev) | CSS utility styling configured in `next.config.ts` and `app/globals.css` |
| Class Utilities | `clsx`, `tailwind-merge` | `2.1.1`, `3.7.3` | Direct (Prod) | Conditional class composition helper in `lib/utils.ts` |
| Icons | `lucide-react` | `1.96.0` | Direct (Prod) | UI icons across pages and components |
| Markdown Rendering | `react-markdown`, `remark-gfm` | `10.1.0`, `4.0.1` | Direct (Prod) | Assistant message formatting in `components/ui/genie-markdown.tsx` |
| Server State & Caching | TanStack Query (`@tanstack/react-query`) | `5.108.9` | Direct (Prod) | API queries, mutations, and cache invalidation across pages and `components/hooks/use-cart.ts` |
| API Communication | Native `fetch` wrapper | built-in | Platform | Typed JSON REST client (`lib/api.ts`) attaching `Authorization`, `X-Request-Id`, and W3C `traceparent` |
| Auth Integration | Firebase JS SDK (`firebase`) | `13.5.1` | Direct (Prod) | Email/Password & Google Sign-In (`lib/firebase.ts`, `components/providers/auth-provider.tsx`) exchanged for backend HS256 JWT |
| Streaming & Real-Time | `fetch` ReadableStream SSE client | built-in | Platform | `lib/sse.ts` for `POST /api/chat` streaming and `GET /api/orders/{id}/events` live order tracking (`components/genie/live-order-tracker.tsx`, `/orders/[id]`) |
| Voice (Browser Default) | Web Speech / MediaRecorder APIs | built-in | Platform | Default TTS (`NEXT_PUBLIC_VOICE_TTS_MODE=browser`) and mic capture (`lib/speech.ts`, `components/hooks/use-voice-input.ts`, `use-voice-output.ts`) |
| Image Delivery | Next.js `images.remotePatterns` (`res.cloudinary.com`) | built-in | Platform | Remote Cloudinary dish/restaurant images (`next.config.ts`, `components/ui/dish-image.tsx`) |
| Maps | Leaflet (`leaflet`, `@types/leaflet`) | `1.9.4`, `1.9.23` | Direct (Prod/Dev) | Address map picker (`components/profile/location-picker.tsx`): click/draggable pin, inline-SVG marker, tiles from Geoapify or OpenStreetMap |
| Observability Headers | Custom correlation helper + RUM scaffold | built-in | Source | `lib/telemetry.ts` (`X-Request-Id`, `traceparent`); `instrumentation-client.ts` holds an **inactive/commented** `@pydantic/logfire-browser` scaffold (not installed due to `@opentelemetry/api` peer conflict with `firebase@13.5.1`) |
| Frontend Testing | Node.js built-in test runner (`node --test`) | Node 20+ | Platform | Unit tests in `lib/*.test.mjs` (password, chat dishes, order tracking, thread groups, errors, address, distance, geo) — no Jest/Vitest/Playwright dependency in `frontend/package.json` |
| Linting | ESLint + `eslint-config-next` | `^10`, `16.5.3` | Direct (Dev) | `npm run lint` (note: ESLint 10 triggers a non-blocking peer warning with `eslint-config-next@16.5.3`) |

---

## 2. Backend (`backend/`)

| Area | Technology | Version (installed) | Type | Usage & Where |
|---|---|---|---|---|
| Language | Python | `3.12` (`>=3.12`) | Runtime | `.python-version`, `backend/Dockerfile` (`python:3.12-slim`) |
| Web Framework | FastAPI | `0.168.3` | Direct (Prod) | App factory, routers, lifespan, OpenAPI (`app/main.py`, `app/api/routes/*`) |
| ASGI Server | Uvicorn (`uvicorn[standard]`) | `0.58.0` | Direct (Prod) | Serves REST API, SSE, and mounted `/mcp` (`--proxy-headers` in prod; ephemeral instance in `evals/run_evals.py`) |
| ASGI Foundation | Starlette | transitive (via FastAPI) | Transitive (Prod) | Middleware (`RequestObservabilityMiddleware`), `UploadFile`, `run_in_threadpool` |
| Validation & Serialization | Pydantic v2 + `pydantic-settings` | `2.14.4` (trans.), `2.16.4` (direct) | Transitive / Direct (Prod) | Typed REST/MCP schemas (`app/schemas/*`, `app/mcp_server/schemas.py`) and env config (`app/core/config.py`) |
| Dependency Injection | FastAPI `Depends` | built-in | Framework | DB session (`get_session`) and JWT auth (`get_current_user`) in `app/api/deps.py` |
| Multipart Uploads | `python-multipart` | `0.0.37` | Direct (Prod) | Required at runtime by FastAPI for `UploadFile` on `POST /api/chat/transcribe` (no direct Python import) |
| Env File Loading | `python-dotenv` | `1.2.4` | Direct (Prod) | **No direct Python import** in `backend/`; `pydantic-settings` loads `.env` directly |
| HTTP Client | `httpx` | `0.29.0` | Direct (Prod) | Agent → `/mcp` Streamable HTTP client (`app/agent/mcp_tools.py`), WeatherAPI (`context_service.py`), voice STT/TTS (`voice_service.py`), evals/smoke tests |
| ORM & DB Driver | SQLAlchemy 2 (async) + `asyncpg` | `2.1.10`, `0.32.0` | Direct (Prod) | Async engine/sessions (`app/core/db.py`), models (`app/models/*`), services (`app/services/*`) |
| Sync PG Driver | `psycopg[binary,pool]` (v3) | `3.3.10` | Direct (Prod) | LangGraph `AsyncPostgresSaver` setup (`scripts/setup_agent_db.py`) and Mem0 Postgres history (`app/agent/mem0_pg_history.py`) |
| Auth & Tokens | Firebase Admin SDK + `PyJWT` | `6.8.0`, `2.15.1` | Direct (Prod) | Firebase ID token verification (`app/core/firebase.py`); HS256 JWT mint/decode separating `user` vs `mcp` token kinds (`app/core/security.py`) |
| Rate Limiting | `slowapi` | `0.1.10` | Direct (Prod) | Route rate limiting (`app/core/limiter.py`, `/api/auth/firebase`, `/api/auth/mcp-token`, `/api/eval/token`); `/mcp` uses custom per-user limiter (Redis with in-memory fallback) |
| Caching & Ephemeral State | Upstash Redis (`upstash-redis`) | `1.10.0` | Direct (Prod, Optional) | Lazy async singleton (`app/core/redis.py`): raw catalog cache, dish lookup, cart origin thread ID, WeatherAPI cache, `/mcp` rate limits. Never caches safety verdicts or auth profiles |
| Background Jobs | Celery + Redis (`celery[redis]`) | `5.7.0` (celery), `8.2.1` (redis) | Direct (Prod, Opt-in) | `app/worker/celery_app.py` + `tasks.py`: `track_order_task` and `sweep_active_orders` beat job for proactive ETA-synced order tracking. **Disabled by default** — requires `CELERY_ENABLED=true` + `CELERY_BROKER_URL`; a broker URL alone never enqueues |
| Background Processing | Lazy evaluation (active); Celery opt-in | — | Design | Order lifecycle simulator (`app/services/simulator.py`) runs deterministically on read with bulk `INSERT ... ON CONFLICT DO NOTHING` and remains the active progression mechanism; Celery worker is present in the codebase but not enabled in the current production deployment |
| Error Handling | Uniform `AppError` JSON envelope | built-in | Source | `app/core/errors.py` + `app/guardrails/codes.py`: `{"error": {"code", "message", "details"}}` across REST and MCP |

---

## 3. Database & Infrastructure

| Area | Technology | Version / Config | Usage & Where |
|---|---|---|---|
| Relational Database | PostgreSQL (Supabase hosted in prod; `pgvector/pgvector:pg17` locally & in CI) | PG 17 | Primary store for users, addresses, catalog (`R001`–`R120`, `D0001`–`D3000`), carts, confirmations, orders, group orders, chat idempotency, LangGraph checkpoints, Mem0 tables |
| Vector Extension | `pgvector` | `0.5.1` (direct dep; extension via SQL) | `twiggy_memories` (`1024`-dim vector table). **No direct `import pgvector` in Python** — used via SQL in `scripts/setup_agent_db.py` and internally by `mem0ai` |
| Schema Migrations | Alembic | `1.20.1` (direct) | 8 sequential migrations in `backend/alembic/versions/`, single head `8b4d5e6f7081` |
| Row Level Security | PostgreSQL RLS | SQL script | Enabled on all 25 `public` tables by `backend/scripts/setup_agent_db.py` |
| Connection Management | SQLAlchemy AsyncEngine + pooler split | `pool_size=10`, `max_overflow=10`, `pool_recycle=240`, `pool_pre_ping=False`, `statement_cache_size=0` | `DATABASE_URL` (transaction pooler `:6543`) for app traffic; `DATABASE_URL_DIRECT` (session pooler `:5432`) for Alembic DDL, LangGraph, and Mem0 |
| Containers | Docker + Docker Compose | `python:3.12-slim` | `backend/Dockerfile` (`uv sync --frozen --no-dev --no-install-project`), `backend/docker-compose.yml` (local PG on port `5433`) |
| API Hosting Config | Render Blueprint | `render.yaml` | Docker web service, `/healthz` health check, startup runs `alembic upgrade head && seed && setup_agent_db && uvicorn`; `twiggy-genie-worker` Celery worker/beat service defined but `CELERY_ENABLED=false` (activate when worker deployed) |
| Web Hosting Target | Vercel | documented in `docs/DEPLOYMENT.md` | Next.js frontend deployment target (no `vercel.json` in repo) |

---

## 4. AI, Agent & MCP Architecture

| Area | Technology | Version | Type | Usage & Where |
|---|---|---|---|---|
| LLM Providers & Models | Gemini, OpenRouter, Groq | `gemini/gemini-3.5-flash-lite` → `openrouter/google/gemini-3.5-flash-lite` → `groq/qwen/qwen3.8-27b` | Active APIs | Ordered failover via `LLM_PROVIDER_ORDER=gemini,openrouter,groq` (`app/agent/llm.py`, `app/core/config.py`) |
| LLM Routing Library | LiteLLM + `langchain-litellm` | `1.115.1`, `0.12.0` | Direct (Prod) | In-process `Router` (`ChatLiteLLMRouter`) with `LLM_TIMEOUT_SECONDS=20.0`, `LLM_TRANSIENT_RETRIES=1`, `LLM_COOLDOWN_SECONDS=30`, cascading fallbacks, `litellm.drop_params=True` |
| OpenAI SDK Package | `openai` | `3.74.1` | Direct (Prod) | **No direct `import openai` in `backend/`**; kept alongside OpenAI-compatible client paths (Mem0 Jina embedder config, LiteLLM, Groq Whisper endpoint) |
| Agent Framework | LangGraph + `langchain-core` | `1.3.6`, `1.9.6` | Direct (Prod, pinned) | `StateGraph` with `guard_input` / `guard_output` stages, `interrupt()` approval gates before `place_order`, `clear_cart` and `cancel_order` (strict `action_id` validation), `MAX_SEARCH_CALLS_PER_TURN=4` cap (`app/agent/graph.py`) |
| Short-Term State | `langgraph-checkpoint-postgres` (`AsyncPostgresSaver`) | `3.3.0` | Direct (Prod, pinned) | Thread-scoped checkpoints in PostgreSQL (`checkpoints`, `checkpoint_blobs`, `checkpoint_writes`, `checkpoint_migrations`) |
| Tool Calling & MCP Server | Official `mcp` Python SDK (`MCPServer`) | `2.4.0` (`>=1.2.0`) | Direct (Prod) | Remote Streamable HTTP server mounted at `/mcp` (`stateless_http=True`), 9 typed tools, verified protocol `2025-03-26` (`app/mcp_server/*`). Genie invokes `/mcp` over HTTP (`app/agent/mcp_tools.py`) |
| Prompt Management | Versioned Python prompt templates | source | Source | `app/agent/prompts.py` (ordering rules, ask-vs-act guidance, English/Roman-script Hinglish mirroring, sparse-search guidance) |
| Long-Term Memory (Vector Store) | Open-source Mem0 (`mem0ai`) + `pgvector` + Postgres history | `2.2.1` (pinned) | Direct (Prod, Optional) | User-scoped `recall()`/`remember()` (`app/agent/memory.py`) with custom `PostgresHistoryManager` (`app/agent/mem0_pg_history.py`, no SQLite). Hybrid recall (`search` + `get_all`) for durable preferences only — never source of truth for cart/group/order state |
| Document / Policy RAG | **Not implemented** | — | — | No policy/document chunking, retrieval, or reranking pipeline exists in the repo; `pgvector` is used solely for Mem0 user preference memory |
| Embedding Model | Jina AI (`jina-embeddings-v3`) | `1024` dims | Active API (Optional) | Configured via OpenAI-compatible base URL (`https://api.jina.ai/v1`) in `app/agent/llm.py` (`JINA_EMBEDDINGS_API_KEY`) |
| Context Management | Server meal period + WeatherAPI + dynamic chips | source | Source | `app/services/context_service.py` (Asia/Kolkata meal periods + optional cached WeatherAPI), `app/services/suggestions_service.py` (`POST /api/chat/suggestions`) |
| AI Safety & Guardrails | Pure Python stdlib modules | stdlib | Source | `app/guardrails/` (zero DB/HTTP/MCP/LLM imports, enforced by `tests/unit/test_guardrails_purity.py`): diet, canonical/custom allergens + name scan, availability, qty (`15`/`50`), high-value (`> ₹2,000`), seed-time prompt-injection sanitizer, off-topic & Hinglish detectors |

---

## 5. External Integrations & Observability

| Area | Technology | Status | Usage & Where |
|---|---|---|---|
| Authentication Provider | Firebase Auth (Email/Password + Google) | Active | Client login (`frontend/lib/firebase.ts`) + Admin verification (`backend/app/core/firebase.py`) |
| Media Storage | Cloudinary (`cloudinary==1.48.0`) | Active (scripts) / Unimported helper | `backend/scripts/upload_images_cloudinary.py` uploads dataset images; `app/core/cloudinary.py` helper module is **not imported by any runtime route or test** |
| Voice STT | Groq Whisper (`whisper-large-v3-turbo`) → Gemini | Optional (in-memory) | `POST /api/chat/transcribe` (`app/services/voice_service.py`), Roman-script Hinglish steering, zero audio stored |
| Voice TTS | Browser Web Speech API (default) / Gemini (`gemini-2.5-flash-preview-tts`) | Optional | `POST /api/chat/tts` when enabled; `voice_tts_provider="browser"` by default |
| Weather Context | WeatherAPI.com (`current.json`) | Optional (backend-only key) | `app/services/context_service.py`, Redis-cached `900s`, degrades gracefully when unconfigured |
| Maps, Geocoding & Routing | Geoapify (with key-free Photon/OSM fallback) | Optional (backend-only key) | `app/services/mapping_service.py` + `app/api/routes/maps.py`: address search, reverse geocoding, routed distance/duration for ETA. Redis-cached, fail-open, capped at 5 req/s and 3,000 credits/day |
| Logging & Distributed Tracing | Pydantic Logfire (`logfire==6.3.0`) + OpenTelemetry (`opentelemetry-api==1.46.2`) | Direct / Transitive (Optional) | `app/core/telemetry.py`: metadata-only by default (`LOGFIRE_CAPTURE_CONTENT=false`), PII/secret scrubbing, FastAPI/HTTPX/SQLAlchemy/`psycopg`/LiteLLM instrumentation. `mcp==2.4.0` emits native OTel spans (do not call `logfire.instrument_mcp()`). Local `.logfire/logfire_credentials.json` discovered via `data_dir` |
| Token Usage & Cost Tracking | `agent.llm_call` span attributes | Active | Extracts provider-reported `usage.cost` (e.g. OpenRouter) first, then LiteLLM `model_cost`; reports `N/A` / unavailable when unpriced (never `$0.00`). Failed provider attempts emit `llm.provider_attempt_failed` |
| Error & Performance Monitoring | Logfire request/query timing + slow thresholds | Active (when token set) | `LOGFIRE_SLOW_REQUEST_MS=1000`, `LOGFIRE_SLOW_QUERY_MS=200`, per-request DB query counts & pool stats; no separate Sentry/Prometheus/Grafana |
| Offline Image Helper | `backend/app/integrations/image_search.py`, `backend/scripts/fetch_images.py` | Untracked offline helper | Not imported by runtime app |

---

## 6. Testing, Quality & Dev Tooling

| Area | Technology | Version | Type | Usage & Where |
|---|---|---|---|---|
| Unit & Integration Testing | `pytest`, `pytest-asyncio` | `9.2.0`, `1.5.0` | Direct (Dev) | `backend/tests/unit/` (32 test files, 235 tests), `backend/tests/integration/` (8 test files) |
| Property-Based Testing | `hypothesis` | `6.177.3` | Direct (Dev) | Guardrail/invariant fuzzing in backend unit tests |
| Adversarial MCP Suite | Custom Python script (`evals/adversarial_test.py`) | source | Source | Live HTTP `/mcp` security & contract suite (19 checks incl. `eval_token_contract`, `exact_9_tools`, allergens, diet, closed restaurants, injections, qty 16, isolation) |
| E2E Agent Evaluation | Custom Python runner (`evals/run_evals.py` + `checkers.py`) | source | Source | Runs `data/intents.json` through real Genie + `/mcp` on isolated `NullPool` DB users; reads `agent.llm_call` OTel spans for token/cost metrics |
| Linting & Formatting | `ruff` | `0.17.8` | Direct (Dev) | Rules `E`, `F`, `I`, `UP`, `B`, line-length `100`, target `py312` (`pyproject.toml`) |
| Type Checking | `mypy` | `2.5.0` | Direct (Dev) | `python_version = "3.12"`, `warn_return_any`, `warn_unused_ignores` |
| Python Package Manager | `uv` + `backend/uv.lock` | — | Tooling | Locked installs locally (`uv sync --all-groups`), in CI, and in Docker (`uv sync --frozen --no-dev --no-install-project`) |
| JS Package Manager | `npm` + `frontend/package-lock.json` | — | Tooling | Frontend dependency management |
| CI/CD | GitHub Actions | `.github/workflows/ci.yml` | CI | Runs `ruff`, `mypy`, `audit_data`, migrations, double-seed idempotency, `setup_agent_db`, `pytest`, and live `evals.adversarial_test` against `pgvector/pgvector:pg17` |

---

## 7. Removed or Explicitly Not Used

The following appeared in older planning docs or earlier revisions and are **not** part of the active stack:

- **Cloudflare AI Gateway** (removed; LiteLLM routes directly to Gemini, OpenRouter, Groq)
- **Pydantic AI** (never used in final agent; replaced by LangGraph + LiteLLM)
- **Vercel AI SDK `useChat`** (replaced by custom `fetch` SSE client in `frontend/lib/sse.ts`)
- **shadcn/ui** and **Recharts** (not in `frontend/package.json`)
- **`argon2-cffi`** (removed; user authentication uses Firebase Auth + HS256 JWT)
- **`psycopg2-binary`** (removed; replaced by `asyncpg` + `psycopg` v3)
- **`zod`** (removed from frontend)
- **WebSockets** (live order tracking and chat streaming use SSE)
- **SQLite Mem0 history** (replaced by `app/agent/mem0_pg_history.py` in Postgres)
- **`groq/llama-3.3-70b-versatile` and `openrouter/google/gemini-2.5-flash`** (deprecated/404; replaced by current models above)
