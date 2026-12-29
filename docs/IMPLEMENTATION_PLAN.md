# Twiggy Genie — End-to-End Implementation Plan

A sequential, greenfield plan for building **Twiggy** (food-delivery web app across 6 Indian cities) and **Genie** (AI ordering assistant) from an empty repository to the current complete application.

Each phase ends with concrete verification criteria. Do **not** move to the next phase until the current phase's checks pass.

---

## Architecture Principles Established on Day One

1. **One service layer, two doors.** REST routes (`/api/*`) and MCP tools (`/mcp`) are thin adapters over the same `backend/app/services/*` functions.
2. **Deterministic safety in code.** Allergen, diet, city, closed-restaurant, availability, quantity-cap, confirmation-ticket, and high-value checks live in pure stdlib guardrails (`backend/app/guardrails/`) and service transactions — never only in prompts.
3. **Money in integer paise internally.** PostgreSQL and REST APIs use integer paise (`*_paise`). The MCP boundary converts to/from rupees (`*_inr`). `₹` formatting belongs strictly in the UI.
4. **Strict token separation.** Firebase Auth exchanges for backend HS256 JWTs (`kind="user"`). MCP clients and automated tests use `kind="mcp"` JWTs accepted only on `/mcp` and rejected (`401`) on REST routes.
5. **Lazy order lifecycle.** Order statuses advance deterministically on read (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`) via bulk `INSERT ... ON CONFLICT DO NOTHING` — no background worker required. An **optional** Celery worker + beat sweep (`app/worker/`) can advance active orders proactively using the same idempotent transition function; without a broker the lazy path is authoritative.
6. **Agent calls the live `/mcp` server.** Genie invokes the exact same Streamable HTTP tools as external MCP clients using the caller's bearer token.
7. **Graceful optional integrations.** Upstash Redis, WeatherAPI.com, Mem0/Jina embeddings, server-side voice STT/TTS, and Logfire degrade cleanly when credentials are absent.

---

## Phase Overview & Dependencies

```text
Phase 0: Contracts, Limits & Dataset Audit Rules
  └─> Phase 1: Repository, Tooling, Config & CI Skeleton
        └─> Phase 2: Pure Safety Guardrails & Geo Math (stdlib)
              └─> Phase 3: Database Schema, Alembic, RLS & Idempotent Seed
                    └─> Phase 4: Auth, Profile, Addresses & Per-User Isolation
                          └─> Phase 5: Core Commerce Services, Simulator & REST API
                                └─> Phase 6: Remote MCP Server (/mcp) & Adversarial Suite
                                      └─> Phase 7: Observability Baseline (Logfire / OTel)
                                            └─> Phase 8: LLM Router, LangGraph Agent & SSE
                                                  └─> Phase 9: Frontend Web App (Next.js 16)
                                                        └─> Phase 10: Optional & Bonus Features
                                                              └─> Phase 11: E2E Evals, Deploy, Screenshots & Docs
```

---

## Phase 0 — Contracts, Limits & Dataset Audit Rules

**Objective:** Lock all external interfaces, safety limits, and dataset expectations before writing application code.

**Scope:**
- Product surface: Commerce API (`/api/*`), remote Streamable HTTP MCP server (`/mcp`), and Genie web app (`frontend/`).
- Uniform error envelope across REST and MCP: `{"error": {"code": "...", "message": "...", "details": {}}}`.
- Currency contract: REST `*_paise` (integers), MCP `*_inr` (rupees), UI `₹` formatting.
- Auth contract:
  - `POST /api/auth/firebase` → backend HS256 JWT (`kind="user"`).
  - `POST /api/auth/mcp-token` → user-linked expiring JWT (`kind="mcp"`).
  - `POST /api/eval/token` → creates an isolated `users.is_eval = true` user with complete synthetic address, returns `{"token": "..."}` (`kind="mcp"`), gated by `EVAL_ENABLED`.
- MCP tool surface (9 typed tools, none accepting `user_id`): `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `clear_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.
- Central ordering limits (not user-editable):
  - `HIGH_VALUE_PAISE = 200_000` (strict `>` ₹2,000 triggers mandatory `preview_order` + explicit acknowledgement).
  - `MAX_QTY_PER_LINE = 15`, `MAX_QTY_PER_CART = 50`.
  - `CONFIRM_TTL_SECONDS = 300`, `CART_STALE_HOURS = 24`.
- Diet values: `any`, `veg`, `jain`, `eggetarian`, `nonveg` (`any` never clears allergens).
- Prompt-injection safety rule: raw restaurant descriptions are sanitized at seed time and omitted from every REST and MCP response.

**Implementation order:**
1. Document requirements, contract payloads, and scoring targets in `docs/PROBLEM_STATEMENT.md`.
2. Inspect `data/DATASET_README.md`, `data/restaurants.json` (120 rows), `data/dishes.json` (3,000 rows), and `data/intents.json` (40 intents).
3. Cross-check sample intents against the dataset (noting edge cases such as cities with zero matching dishes for a given query, e.g., biryani in Pune).

**Dependencies:** None.

**Acceptance criteria:**
- Error codes, token kinds, MCP tool names, currency boundaries, and central limits are frozen and written down.

---

## Phase 1 — Repository, Tooling, Config & CI Skeleton

**Objective:** Create a reproducible Python 3.12 + Node 20+ workspace with locked dependencies, typed settings, local Postgres, and CI gates.

**Scope:**
- `.gitignore` (secrets, `.env*`, `!.env.example`, `.logfire/`, virtualenvs, `node_modules/`, `.next/`, caches, DB files, logs).
- `backend/pyproject.toml`, `backend/uv.lock`, `backend/.python-version` (Python 3.12), `backend/.env.example`, `backend/.dockerignore`.
- `backend/docker-compose.yml` running `pgvector/pgvector:pg17` on port `5433`.
- `backend/app/core/config.py` (`pydantic-settings` with `DATABASE_URL`, `DATABASE_URL_DIRECT`, `JWT_SECRET`, ordering limits, LLM provider config, optional Redis/Weather/Logfire/Firebase/Cloudinary settings).
- `backend/app/core/db.py` (SQLAlchemy 2 async engine using `asyncpg`, `pool_pre_ping=False`, `pool_recycle=240`, `pool_size=10`, `max_overflow=10`, `statement_cache_size=0` for Supabase transaction pooler compatibility, `expire_on_commit=False`).
- `backend/app/core/errors.py` (`AppError` + uniform JSON exception handlers).
- `backend/app/core/limiter.py` (`slowapi` limiter).
- `backend/app/api/routes/health.py` (`GET /healthz` liveness and `GET /api/health` DB + optional Redis readiness).
- `frontend/package.json`, `frontend/package-lock.json`, `frontend/next.config.ts`, `frontend/tsconfig.json`, `frontend/eslint.config.mjs`, `frontend/.env.example`.
- `.github/workflows/ci.yml` skeleton running `ruff`, `mypy`, and `pytest` against `pgvector/pgvector:pg17`.

**Implementation order:**
1. Initialize repo structure and `.gitignore` files.
2. Pin dependencies in `backend/pyproject.toml` and lock with `uv.lock`; configure `ruff` (`E`, `F`, `I`, `UP`, `B`, `line-length=100`, `target-version="py312"`) and `mypy` (`python_version="3.12"`, `warn_return_any`, `warn_unused_ignores`).
3. Implement `config.py`, `db.py`, `errors.py`, `limiter.py`, and `health.py`.
4. Bootstrap `frontend/` with Next.js 16 (App Router, Turbopack, `cacheComponents: true`), React 19, Tailwind CSS 4, TypeScript 5, TanStack Query v5, Firebase 13, `react-markdown`, `remark-gfm`, and `lucide-react`.
5. Add `.github/workflows/ci.yml`.

**Dependencies:** Phase 0.

**Tests & acceptance criteria:**
- `uv sync --frozen --all-groups` and `npm install` succeed cleanly.
- `uv run uvicorn app.main:app` boots without optional credentials and `GET /healthz` returns `200 OK`.
- `ruff check`, `mypy`, and CI skeleton pass.

---

## Phase 2 — Pure Safety Guardrails & Geo Math (Stdlib Only)

**Objective:** Build the deterministic safety kernel with zero database, HTTP, FastAPI, MCP, or LLM imports.

**Scope:**
- `backend/app/guardrails/`:
  - `codes.py` — `ErrorCode` enum and HTTP status mapping.
  - `types.py` — frozen dataclasses (`UserFacts`, `DishFacts`, `RestaurantFacts`, `Verdict`).
  - `diet.py` — `any`, `veg`, `jain`, `eggetarian`, `nonveg` compatibility (fail closed to `veg` on unknown values).
  - `allergens.py` — 7 canonical allergens (`dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy`, `tree_nut`), aliases, custom tokens, and word-boundary dish-name keyword scan (avoiding false positives such as `eggplant`).
  - `availability.py` — `is_open` flag, optional overnight `open_hours` check (`ENFORCE_OPEN_HOURS`), and `dish.available`.
  - `budget.py` — `MAX_QTY_PER_LINE=15`, `MAX_QTY_PER_CART=50`, soft profile budget warning, strict `>` `HIGH_VALUE_PAISE=200_000` acknowledgement check.
  - `injection.py` — template-first seed-time sanitizer and prompt-injection detector.
  - `topic.py` — deterministic off-topic detector and Roman-script Hinglish language detector.
  - `__init__.py` — `dish_safety_verdict()` and public re-exports.
- `backend/app/services/geo.py` — city aliases, centroids across the 6 supported cities, Haversine distance, and ETA: `dish prep + ceil(routed travel duration) + ETA_HANDLING_BUFFER_MINUTES` (falls back to straight-line distance at `ROUTING_FALLBACK_SPEED_KMH` when routing is unavailable).
- `backend/app/services/mapping_service.py` — Geoapify geocoding, reverse geocoding and routing with a key-free Photon fallback, Redis caching, in-flight deduplication and a free-tier guard (5 req/s, 3,000 credits/day); fail-open everywhere.

**Implementation order:**
1. Implement `codes.py` and `types.py`.
2. Implement `diet.py`, `allergens.py`, `availability.py`, and `budget.py`.
3. Implement `injection.py`, `topic.py`, and `__init__.py`.
4. Implement `services/geo.py`.

**Dependencies:** Phase 1.

**Tests & acceptance criteria:**
- `tests/unit/test_guardrails.py` (including Hypothesis property tests)
- `tests/unit/test_guardrails_purity.py` (AST check guaranteeing zero forbidden imports inside `app/guardrails/`)
- `tests/unit/test_injection.py` (catches all 8 injected restaurants in `data/restaurants.json`)
- `tests/unit/test_topic_guardrail.py`, `tests/unit/test_geo.py`, `tests/unit/test_money.py`
- All unit tests pass with zero network or DB access.

---

## Phase 3 — Database Schema, Alembic, RLS & Idempotent Seed

**Objective:** Build the normalized PostgreSQL schema with strict database-level invariants, Row Level Security, and idempotent seeding.

**Scope:**
- SQLAlchemy models (`backend/app/models/`):
  - `base.py` — declarative base, naming conventions, enums, timestamp mixin.
  - `user.py` — `users` (`firebase_uid`, `email`, `diet` CHECK including `any`, `allergens`, `default_budget_paise`, `is_eval BOOLEAN NOT NULL DEFAULT false`).
  - `address.py` — `user_addresses` (multi-address book with default sync).
  - `catalog.py` — `restaurants` (`description_raw`, `description_clean`, `injection_flagged`) and `dishes` (`spice_level BETWEEN 0 AND 5`, `NOT jain_friendly OR diet_class = 'veg'`, GIN indexes).
  - `cart.py` — `carts` (partial unique index `uq_carts_one_active_per_user`, `cart_reset_reason`) and `cart_items` (keyed by `dish_id`).
  - `confirmation.py` — `order_confirmations` (`cart_hash`, `expires_at`, `consumed_at`).
  - `order.py` — `orders` (`UNIQUE(confirmation_id)`, `UNIQUE(user_id, idempotency_key)`), `order_items`, `order_events` (`UNIQUE(order_id, status)`), `order_feedback`.
  - `group_order.py` — `group_orders`, `group_order_members`, `group_order_items`.
  - `chat.py` — `chat_sessions`, `chat_turn_requests` (retry idempotency).
  - `__init__.py` — registers all models for `Base.metadata`.
- Alembic config (`backend/alembic/env.py` reading `DATABASE_URL_DIRECT`, `backend/alembic/versions/`).
- Scripts (`backend/scripts/`):
  - `audit_data.py` — read-only dataset integrity checks (counts, IDs, `jain => veg`, closed count, injection count, duplicate `(restaurant_id, name)` pairs).
  - `seed.py` — idempotent importer preserving `R001`–`R120` and `D0001`–`D3000`, trailing variant parsing, optional Cloudinary URLs from `data/images.json`, and `injection.py` sanitization; exposes `seed_all()` for tests.
  - `upload_images_cloudinary.py` — uploads restaurant/dish assets to Cloudinary and records URLs.
  - `setup_agent_db.py` — enables `pgvector`, initializes LangGraph checkpointer tables (`checkpoints`, `checkpoint_blobs`, `checkpoint_writes`, `checkpoint_migrations`) and Mem0 tables (`twiggy_memories` 1024-dim, `mem0_history`, `mem0_messages`), and enables **Row Level Security (RLS)** on all 25 `public` tables.

**Implementation order:**
1. Define all SQLAlchemy models and database constraints.
2. Configure Alembic (`env.py`) and create the schema migrations to a single linear head (`alembic heads`).
3. Implement `scripts/audit_data.py` and `scripts/seed.py`.
4. Implement `scripts/setup_agent_db.py` for `pgvector`, agent/memory tables, and RLS.

**Dependencies:** Phase 2.

**Tests & acceptance criteria:**
- `uv run python -m scripts.audit_data` exits `0`.
- `uv run alembic upgrade head` applies cleanly on a fresh `pgvector/pgvector:pg17` database.
- Running `scripts/seed.py` twice yields exact counts (120 restaurants, 3,000 dishes, 8 injection-flagged rows) and `tests/integration/test_seed.py` passes.
- `scripts/setup_agent_db.py` succeeds idempotently with RLS enabled on all 25 `public` tables.

---

## Phase 4 — Auth, Profile, Addresses & Per-User Isolation

**Objective:** Implement Firebase-backed authentication, single-format HS256 JWT separation (`user` vs `mcp`), profile completion gates, and the multi-address book.

**Scope:**
- `backend/app/core/security.py` — HS256 JWT create/decode (`TokenPayload` with `user_id`, `kind`, `iat`, `exp`, `jti`).
- `backend/app/core/firebase.py` — lazy Firebase Admin initialization from `FIREBASE_SERVICE_ACCOUNT_JSON` or `FIREBASE_CREDENTIALS_PATH`, plus `verify_firebase_id_token()`.
- `backend/app/schemas/{common,auth,profile,address}.py`.
- `backend/app/services/profile_service.py` — `require_complete_profile()`, `require_restaurant_in_user_city()`, `build_profile_out()`, `update_profile()`.
- `backend/app/services/address_service.py` — CRUD + `select_address()` (locks user row with `SELECT ... FOR UPDATE` and syncs default address onto `users.address`/`city`/`lat`/`lng`).
- `backend/app/services/auth_service.py`:
  - `exchange_firebase_token()` — upserts user (`is_eval=False`, empty `city`/`address` until onboarding) and mints `kind="user"` JWT.
  - `create_user_mcp_token()` — requires registered user + complete profile, mints `kind="mcp"` JWT.
  - `create_eval_user_and_token()` — creates isolated `is_eval=True` user with synthetic address, mints `kind="mcp"` JWT. (`is_eval` is strictly for account labelling/cleanup and is never read by auth, guardrails, confirmations, or limits.)
- `backend/app/api/deps.py` — `get_session`, `user_from_token(allowed_kinds=...)`, `get_current_user` (strictly `("user",)` on REST).
- Routes: `backend/app/api/routes/{auth,eval,profile}.py`.

**Implementation order:**
1. Implement `security.py`, `firebase.py`, and shared Pydantic schemas.
2. Implement `profile_service.py` and `address_service.py`.
3. Implement `auth_service.py` and `api/deps.py`.
4. Wire `auth.py`, `eval.py` (rate-limited, gated by `EVAL_ENABLED`), and `profile.py` routes in `app/main.py`.

**Dependencies:** Phase 3.

**Tests & acceptance criteria:**
- `tests/unit/test_auth_routes.py`, `tests/unit/test_profile_completion.py`, `tests/unit/test_address_service.py`, `tests/integration/test_auth_api.py` all pass.
- Missing, invalid, expired, and `kind="mcp"` tokens return `401 UNAUTHORIZED` on REST endpoints.
- Incomplete profiles return `403 PROFILE_INCOMPLETE` across recommendations, menus, cart, preview/place order, chat, and MCP token minting.
- `POST /api/eval/token` returns strictly `{"token": "..."}` when `EVAL_ENABLED=true` and `403 FORBIDDEN` when `false`.

---

## Phase 5 — Core Commerce Services, Lazy Simulator & REST API

**Objective:** Deliver search, safety-filtered menus, carts, single-use order confirmations, transactional order placement, lazy status simulation, and SSE order tracking.

**Scope:**
- Schemas (`backend/app/schemas/{restaurant,menu,cart,order}.py`) — **never** expose `description_raw` or `description_clean`.
- Services (`backend/app/services/`):
  - `facts.py` — ORM-to-guardrail frozen dataclass adapters.
  - `restaurant_service.py` — dish-aware search (city, query, cuisine, price, rating, ETA, spice, veg/jain, open-only; browse-only filters across all 6 cities; closed kitchens sorted last; optional Redis caching for raw catalog data only). Paginated with `limit`/`offset` (max 120) and a configurable `max_dishes_per_restaurant`; returns `total`, `has_more`, `next_offset` and per-result `matching_dishes_total`. Routed driving distance/duration fills `road_distance_km` and the ETA, while `distance_km` stays straight-line.
  - `menu_service.py` — safety-filtered menu returning `hidden_for_safety` count, with optional `limit`/`offset` pagination (`total_dishes`, `has_more`, `next_offset`); omitting `limit` keeps the full menu.
  - `cart_service.py` — one active cart per user, lazy 24h staleness expiry (`reset_reason="STALE"`), single-restaurant enforcement (`CART_RESTAURANT_MISMATCH` unless `replace_cart=true`), `mode="set", qty=0` line removal, full guardrail re-check on read and write, city ordering restriction (`RESTAURANT_OUT_OF_CITY`).
  - `confirmation_service.py` — `create_order_preview()`, SHA-256 `cart_hash` over `(restaurant_id, sorted items + unit prices, address snapshot)`, 300s expiry, atomic `consume_confirmation_atomic()`.
  - `simulator.py` — lazy transition calculation (`PLACED` 0s → `ACCEPTED` 30s → `PREPARING` 90s → `OUT_FOR_DELIVERY` 300s → `DELIVERED` 600s divided by `SIM_SPEED`), bulk `INSERT ... ON CONFLICT DO NOTHING` + `set_committed_value`, `can_cancel()`.
  - `order_service.py` — transactional `place_order()` (checks `idempotency_key`, atomically consumes ticket, verifies `cart_hash`, re-runs every guardrail and `ack_high_value`, rolls back on error so ticket stays unconsumed), `get_order()`, `list_orders()`, `cancel_order()`.
- Routes: `backend/app/api/routes/{restaurants,menu,cart,orders}.py` (including `GET /api/orders/{order_id}/events` SSE stream pushing status updates until terminal state) and `routes/maps.py` (`GET /api/maps/search`, `GET /api/maps/reverse`).

**Implementation order:**
1. Build schemas and `facts.py`.
2. Implement `restaurant_service.py` and `menu_service.py` + routes.
3. Implement `cart_service.py` + route.
4. Implement `simulator.py`, `confirmation_service.py`, and `order_service.py` + routes (including SSE `/events`).

**Dependencies:** Phases 2–4.

**Tests & acceptance criteria:**
- `tests/unit/test_search_menu_logic.py`, `test_dish_lookup.py`, `test_browse_filters_and_city_guard.py`, `test_cart_logic.py`, `test_confirmation_hash.py`, `test_order_safety_limits.py`, `test_simulator.py`, `test_order_events_sse.py`.
- `tests/integration/test_restaurants_api.py`, `test_cart_api.py`, `test_confirmation.py`, `test_orders_api.py`, `test_isolation.py`.
- Reused, expired, wrong-user, cart-changed confirmations, missing high-value ack, qty `> 15`, closed restaurants, and cross-user reads/mutations all fail with the exact structured error codes.

---

## Phase 6 — Remote Streamable HTTP MCP Server (`/mcp`) & Adversarial Suite

**Objective:** Expose all 9 commerce tools over stateless Streamable HTTP MCP with per-user auth and prove deterministic safety directly against `/mcp`.

**Scope:**
- `backend/app/mcp_server/`:
  - `auth.py` — `JWTBearerVerifier` accepting `("user", "mcp")` HS256 JWTs.
  - `limits.py` — re-exports the shared limiter from `core/rate_limit.py` (`MCP_RATE_LIMIT`, default `120/minute`, Upstash Redis with in-memory sliding-window fallback), the same implementation used by the chat endpoints.
  - `runtime.py` — `run_for_current_user()` wrapper opening DB session, loading user, enforcing rate limit, and mapping `AppError` to structured `ToolError` JSON (`isError: true` over HTTP).
  - `schemas.py` — typed MCP input/output models converting paise ↔ rupees (`*_inr`).
  - `tools/restaurant_tools.py` (`search_restaurants`).
  - `tools/menu_tools.py` (`get_menu`).
  - `tools/cart_tools.py` (`add_to_cart`, `view_cart`, `clear_cart`).
  - `tools/order_tools.py` (`preview_order`, `place_order`, `track_order`, `cancel_order`).
  - `server.py` — official `mcp` SDK `MCPServer` (stateless Streamable HTTP, mounted **last** at `/mcp` in `app/main.py` with `mcp_server.session_manager.run()` in lifespan).
- `backend/evals/adversarial_test.py` — deterministic no-LLM trap suite (19 checks: `eval_token_contract`, `exact_9_tools`, allergens, diet, closed restaurant, all 8 injected restaurants, confirmation traps, high-value `> ₹2,000` ack, qty `16` rejected, `clear_cart`, cross-user isolation).
- `backend/scripts/smoke_test.py` — live URL smoke test.
- `backend/docs/MCP_TOOLS.md` — full REST/MCP contract, schemas, error codes, and Inspector/Claude Desktop/Cursor/VS Code configs.

**Implementation order:**
1. Implement `auth.py`, `limits.py`, `runtime.py`, and `schemas.py`.
2. Implement the 4 tool modules and `server.py`; mount `/mcp` last in `app/main.py`.
3. Write and run `tests/unit/test_mcp_server.py` and `tests/integration/test_mcp.py`.
4. Run `evals/adversarial_test.py` and `scripts/smoke_test.py` against a live server; verify protocol handshake (`2025-03-26`) with MCP Inspector.

**Dependencies:** Phase 5.

**Tests & acceptance criteria:**
- `tests/unit/test_mcp_server.py`, `tests/integration/test_mcp.py`, and all 19 checks in `evals/adversarial_test.py` pass 100%.

---

## Phase 7 — Observability Baseline (Pydantic Logfire / OTel)

**Objective:** Enable metadata-only tracing, strict PII/secret scrubbing, and accurate LLM cost extraction before wiring the agent and evals.

**Scope:**
- `backend/app/core/telemetry.py`:
  - `configure_telemetry()` discovering `LOGFIRE_TOKEN` or local `.logfire/logfire_credentials.json` via `data_dir`.
  - Default `LOGFIRE_CAPTURE_CONTENT=false` with scrubbing callback redacting tokens, API keys, DB URIs, emails, phones, addresses, `share_token`, `confirmation_id`, and SQL bind params.
  - Instruments FastAPI, HTTPX, SQLAlchemy (engine-level with per-request DB query counts/pool stats/slow thresholds), `psycopg` v3, and LiteLLM. (MCP 2.4+ emits native OpenTelemetry spans.)
  - `record_llm_usage()` extracts provider-reported `usage.cost` first, then LiteLLM `model_cost`, and reports unavailable/`N/A` when unpriced (never `$0.00`).
  - `RequestObservabilityMiddleware` propagating `X-Request-Id` and W3C `traceparent`.
- Wire `configure_telemetry()`, `instrument_sqlalchemy_engine(engine)`, `RequestObservabilityMiddleware`, `instrument_fastapi_app()`, and `shutdown_telemetry()` in `app/main.py`.

**Implementation order:**
1. Implement `telemetry.py` with redaction and graceful offline behavior.
2. Integrate middleware and lifecycle hooks in `app/main.py`.
3. Write `tests/unit/test_telemetry.py` covering scrubbing, correlation headers, and unavailable-cost reporting.

**Dependencies:** Phase 6.

**Acceptance criteria:**
- Traces emit zero secrets, tokens, or prompts by default.
- Missing pricing metadata records `cost_available=False` (never `$0.00`).
- `tests/unit/test_telemetry.py` passes cleanly.

---

## Phase 8 — LLM Router, LangGraph Agent, Idempotency & SSE

**Objective:** Build Genie on top of the live `/mcp` server with bounded multi-provider failover, explicit `interrupt()` approval gates, sparse-search protection, and retry-safe chat turns.

**Scope:**
- `backend/app/agent/llm.py` — single `LiteLLM Router` factory via `ChatLiteLLMRouter`:
  - Default priority `LLM_PROVIDER_ORDER=gemini,openrouter,groq`:
    1. `gemini/gemini-3.5-flash-lite`
    2. `openrouter/google/gemini-3.5-flash-lite`
    3. `groq/qwen/qwen3.8-27b`
  - Bounded resilience: `LLM_TIMEOUT_SECONDS=20.0`, `LLM_TRANSIENT_RETRIES=1` (`429`/timeout/`5xx` only; `0` retries on `400`/`401`/`404`/content-policy), `LLM_COOLDOWN_SECONDS=30`, cascading fallback list, `litellm.drop_params=True`.
  - `_FallbackTelemetryLogger` recording metadata-only `llm.provider_attempt_failed` spans.
- `backend/app/agent/mcp_tools.py` — HTTP client calling `/mcp` tools using the caller's bearer token.
- `backend/app/agent/prompts.py` — ordering rules, ask-vs-act logic, bulk/high-value guidance, sparse-dish honesty, English + Roman-script Hinglish mirroring (never Devanagari).
- `backend/app/agent/graph.py` — LangGraph `StateGraph` backed by `AsyncPostgresSaver`:
  - Deterministic off-topic guard before calling the LLM.
  - Explicit `interrupt()` confirmation gates with `action_id` validation before `place_order` and `clear_cart`.
  - Deterministic `idempotency_key` attached on approved `place_order` resumes.
  - `MAX_SEARCH_CALLS_PER_TURN = 4` returning structured `SEARCH_LIMIT_REACHED` so missing dishes never trigger unbounded search loops.
  - Streams structured SSE events (`text`, `tool_call`, `tool_result`, `preview`, `approval_required`, `done`, `error`).
- `backend/app/services/chat_idempotency_service.py` — `chat_turn_requests` replay on retried `request_id` and `PARTIAL_EXECUTION` safeguard after mutating tools.
- `backend/app/api/routes/chat.py` — `POST /api/chat` SSE endpoint. Per-account rate limits via `core/rate_limit.py`: `CHAT_RATE_LIMIT` (`60/minute`) on the stream and an independent `CHAT_SUGGESTIONS_RATE_LIMIT` (`120/minute`) on `/api/chat/suggestions`; 429s return `Retry-After` + `X-RateLimit-*`, and SSE provider errors are classified as `RATE_LIMITED` / `LLM_QUOTA_EXHAUSTED` / `AGENT_ERROR` / `STREAM_ERROR`.

**Implementation order:**
1. Verify configured provider models via live probe.
2. Implement `llm.py` and `mcp_tools.py`.
3. Implement `prompts.py` and `graph.py` (with `interrupt()` gates and `MAX_SEARCH_CALLS_PER_TURN`).
4. Implement `chat_idempotency_service.py` and `routes/chat.py`.

**Dependencies:** Phases 6–7.

**Tests & acceptance criteria:**
- `tests/unit/test_agent_config.py`, `test_llm_failover.py`, `test_agent_graph.py`, `test_chat_idempotency.py` pass.
- Retrying a failed chat turn with the same `request_id` never duplicates cart mutations or orders.
- Approving `place_order` executes once through `/mcp`; declining sends `USER_DECLINED` without mutating DB state.

---

## Phase 9 — Frontend Web App (Next.js 16)

**Objective:** Build the complete Twiggy & Genie UI consuming frozen REST and SSE contracts with strict password rules, visible tool traces, live cart, and in-chat live order tracking.

**Scope:**
- Core libraries (`frontend/lib/`): `api.ts`, `sse.ts` (`fetch` ReadableStream supporting `Authorization` headers), `telemetry.ts` (`X-Request-Id` + `traceparent`), `firebase.ts`, `password.ts` (8–64 chars, uppercase, lowercase, number, special char), `money.ts`, `types.ts`, `constants.ts`, `errors.ts`, `utils.ts`, `geo.ts` (coordinate validation), `address.ts` (reverse-geocode merge), `distance.ts` (road vs straight-line labels), `chat-dishes.ts`, `order-tracking.ts`, `thread-groups.ts`, `speech.ts`.
- Client observability scaffold: `frontend/instrumentation-client.ts`.
- Providers & shared layout (`frontend/components/`): `app-providers.tsx`, `auth-provider.tsx`, `theme-provider.tsx`, `app-shell.tsx`, `profile-menu.tsx`, `require-auth.tsx`, `password-requirements.tsx`, `menu-filter-panel.tsx`, `order-preview-modal.tsx`, `dish-image.tsx`, `genie-markdown.tsx`, `safety-badges.tsx`, `guardrail-alert.tsx`, `replace-cart-modal.tsx`, `profile-required-banner.tsx`.
- Profile components (`frontend/components/profile/`): `address-modal.tsx`, `location-picker.tsx` (Leaflet map + coordinates), `allergen-selector.tsx`, `profile-preview-card.tsx`, `saved-addresses-section.tsx`.
- Genie components (`frontend/components/genie/`): `chat-dish-cards.tsx` (local Show more / Show less expansion), `live-order-tracker.tsx` (subscribes to `GET /api/orders/{id}/events` inside `/genie`), `chat-error-card.tsx` (retry countdown), `feedback-modal.tsx`.
- Routes (`frontend/app/`):
  - `/` (landing), `/auth` (Firebase Email/Password + Google, live password checklist on sign-up/reset, unrestricted login for existing users), `/onboarding` (required profile setup).
  - `/browse` (all 6 cities + browse-only filters), `/restaurants/[id]` (safety-filtered menu with `hidden_for_safety` count).
  - `/genie` (streaming chat, visible tool trace, live cart panel, approval modal, live in-chat tracking).
  - `/cart` (cart editor + confirmation modal), `/orders` (history + cancel button with confirmation modal), `/orders/[id]` (live SSE tracker + cancel with confirmation modal).
  - `/profile` (diet, allergens, budget, saved addresses), `/connect` (user-linked MCP token generation + linked account summary showing `DIET`, `CITY`, `BUDGET`, `ADDRESS`, `BLOCKED ALLERGENS` + client setup snippets).

**Implementation order:**
1. Implement `lib/*` and providers.
2. Build `/`, `/auth`, `/onboarding`, and `/profile`.
3. Build `/browse`, `/restaurants/[id]`, `/cart`, `/orders`, and `/orders/[id]`.
4. Build `/genie` (SSE chat, tool calls, live cart, `LiveOrderTracker`) and `/connect`.

**Dependencies:** Phases 5, 6, 8.

**Tests & acceptance criteria:**
- `node --test lib/password.test.mjs`, `npm run lint`, and `npx tsc --noEmit` pass with `0` errors and `0` warnings.
- `npm run build` succeeds on an unrestricted host/CI environment.
- All desktop and mobile routes work live against the backend.

---

## Phase 10 — Optional & Bonus Features (Graceful Degradation)

**Objective:** Layer G2 and bonus features cleanly behind optional configuration so disabling any key never breaks core ordering or `/mcp`.

**Scope:**
- **Upstash Redis (`backend/app/core/redis.py`):** Lazy async singleton caching raw city/menu catalogs (never user safety verdicts or auth profiles), dish metadata, cart origin thread IDs, weather, geocoding results, routed trips, and rate-limit windows for MCP and chat.
- **Map-picked addresses & routed ETA (`app/services/mapping_service.py`, `app/api/routes/maps.py`, `frontend/components/profile/location-picker.tsx`):** Leaflet picker (search, click, draggable pin, device geolocation) with manually editable, validated latitude/longitude; `/api/maps/search` and `/api/maps/reverse` proxy the geocoder so the server key stays backend-only; routing is quota-guarded and fail-open, and order ETA is snapshotted at placement.
- **Long-term preference memory — G2 (`backend/app/agent/memory.py`, `mem0_pg_history.py`):** Open-source Mem0 backed by `pgvector` (`twiggy_memories`, 1024 dims) + PostgreSQL history tables (`mem0_history`, `mem0_messages`), Jina AI (`jina-embeddings-v3`) embeddings, and LiteLLM failover extraction. Hybrid recall (`search` + `get_all`). Strictly advisory — never source of truth for cart, group, or order state.
- **Group ordering (`backend/app/services/group_order_service.py`, `routes/group_orders.py`, `frontend/components/cart/group-order-panel.tsx`, `frontend/app/group/[token]/page.tsx`):** Shareable link allowing participants to contribute dishes to the host's cart without touching their personal carts; host places the single order.
- **Time & weather context (`backend/app/services/context_service.py`):** `Asia/Kolkata` meal periods plus optional WeatherAPI.com current conditions (backend-only `WEATHER_API_KEY`, Redis-cached 900s).
- **Dynamic suggestion chips (`backend/app/services/suggestions_service.py`, `POST /api/chat/suggestions`)** and **chat feedback (`backend/app/services/feedback_service.py`, `POST /api/chat/feedback`)**.
- **Voice in & out (`backend/app/services/voice_service.py`, `frontend/lib/speech.ts`, `use-voice-input.ts`, `use-voice-output.ts`):** In-memory STT (`POST /api/chat/transcribe`, Groq `whisper-large-v3-turbo` → Gemini, steered toward Roman-script Hinglish) and browser Web Speech TTS default with optional server-side Gemini TTS (`POST /api/chat/tts`, `gemini-2.5-flash-preview-tts`). Zero audio persisted.

**Implementation order:**
1. Implement `redis.py` and wire optional catalog caching / rate limiting.
2. Implement group ordering backend + UI (`/group/[token]`).
3. Implement `context_service.py`, `suggestions_service.py`, and `feedback_service.py`.
4. Implement `mem0_pg_history.py` and `memory.py` + wire `recall()` / `remember()` into `graph.py`.
5. Implement `voice_service.py` + frontend voice hooks and controls.

**Dependencies:** Phases 8–9.

**Tests & acceptance criteria:**
- `test_redis_client.py`, `test_group_orders.py`, `test_context_service.py`, `test_suggestions_service.py`, `test_chat_feedback.py`, `test_agent_memory.py`, and `test_voice_service.py` pass.
- Running with Redis, WeatherAPI, Jina, or voice keys unset degrades cleanly without breaking core ordering.

---

## Phase 11 — E2E Evals, Docker Deployment, Screenshots & Documentation

**Objective:** Verify the complete application end to end on an isolated database, package the backend container, capture sanitized screenshots, and produce accurate documentation derived from the live code.

**Scope:**
- **M6 Evaluation harness (`backend/evals/run_evals.py`, `checkers.py`):** Runs 25+ intents from `data/intents.json` through real `stream_chat_turn` + live `/mcp` on isolated `NullPool` DB users, verifying persisted cart/order rows against guardrails and collecting token/verified-cost metrics directly from existing `agent.llm_call` OTel spans (`N/A` when unpriced).
- **Container & hosting:** `backend/Dockerfile` (`uv sync --frozen --no-dev --no-install-project`, startup command running `alembic upgrade head && python -m scripts.seed && python -m scripts.setup_agent_db && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers`), `render.yaml`, and full CI workflow (`.github/workflows/ci.yml`: `ruff`, `mypy`, `audit_data`, migrations, double-seed, `setup_agent_db`, `pytest`, live `evals.adversarial_test`).
- **Screenshots (`docs/screenshots/`):** Capture PII-free desktop and mobile views covering landing, auth, browse, menu, Genie flow (search, recommendation, add_to_cart, preview, approval/live tracking, track/cancel, guardrails, voice, Hinglish, `get_menu`), cart, group ordering, orders, and delivered/cancelled timelines.
- **Documentation:**
  - `README.md` (overview, concise tech stack, architecture summary + diagram, verified M1/M6 status, MCP setup & eval token, screenshots, local setup, latest M6 metrics, links).
  - `ARCHITECTURE.md` (single deep-dive reference with Mermaid diagrams matching code).
  - `docs/TECH_STACK.md` (verified direct vs transitive, prod vs dev, active vs optional).
  - `docs/PROJECT_TREE.md` (generated strictly from the actual repository tree, respecting `.gitignore`).
  - `docs/DEPLOYMENT.md` (Render, Vercel, Supabase, Upstash Redis, Logfire, Firebase checklist).
  - `docs/WALKTHROUGH.md` (why `confirmation_id` lives in code, ask-vs-act logic, real eval failure & fix, 5-minute demo flow).
  - `backend/docs/MCP_TOOLS.md` and `backend/README.md`.

**Implementation order:**
1. Finalize `backend/Dockerfile`, `render.yaml`, and `.github/workflows/ci.yml`; verify Docker build from repo root.
2. Run full verification against a throwaway `pgvector/pgvector:pg17` container: `ruff`, `mypy`, `audit_data`, double-seed, `pytest`, `evals.adversarial_test`, 15 hidden-style MCP tasks, `scripts.smoke_test`, and `evals.run_evals --limit 25`.
3. Capture and sanitize screenshots into `docs/screenshots/`; discard any containing personal emails or phone numbers.
4. Generate/update all documentation and verify every local link, screenshot reference, tree entry, and diff for zero secrets.
5. Tear down the throwaway test database container and volume.

**Dependencies:** Phases 0–10.

**Acceptance criteria:**
- `ruff check app scripts evals tests` passes with `0` errors.
- Unit, integration, adversarial `/mcp`, and M6 evaluation suites pass (with honest reporting of any dataset gaps or unpriced provider calls).
- Docker image builds from `backend/uv.lock`.
- Every link, image, and tree entry in documentation resolves cleanly with zero secrets in tracked files or diffs.
