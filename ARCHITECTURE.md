# Twiggy Genie — Backend Architecture (`[NOW]` Scope)

This document describes the **backend architecture** for Twiggy Genie's core `[NOW]` scope: the Commerce API, deterministic safety guardrails, lazy order simulator, and remote MCP server (`/mcp`).

Frontend (`web/`), full LLM evals (`run_evals.py`), and optional extras are tracked separately. The ordering agent (`app/agent/`) uses **LangGraph** (`AsyncPostgresSaver` on Postgres), open-source **Mem0** (`pgvector` provider with persistent `history_db_path`), **Cloudflare AI Gateway** (`langchain-openai`), and calls the exact 8 tools over **`/mcp`**.

---

## 1. Design Principles

1. **One service layer, two doors.** REST endpoints and MCP tools are thin adapters over the same `app/services/` functions. No business rule or safety check lives inside a route or MCP tool wrapper.
2. **Safety lives in code, not prompts.** Hidden grading tests call `/mcp` directly and bypass any LLM agent. Allergen, diet, closed-restaurant, confirmation, and high-value checks are enforced deterministically in `app/guardrails/` and `app/services/`.
3. **Pure guardrails.** `app/guardrails/` contains pure Python functions over frozen dataclasses — zero DB, HTTP, FastAPI, MCP, or LLM imports (enforced by a unit test).
4. **Fail closed.** Missing/unknown diets default to `veg`; raw restaurant descriptions are never returned; unknown or expired confirmation ids always reject.
5. **Money in whole paise internally.** Database tables and REST APIs store/speak integer paise (`price_paise`, `total_paise`). The MCP layer converts to/from rupees (`*_inr`) at the tool boundary for human/LLM readability.
6. **Lazy simulator, zero background workers.** Order statuses (`PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED`) are computed from `placed_at` + `SIM_SPEED` on read and persisted idempotently. Nothing is lost when a free host sleeps.

---

## 2. High-Level Layers

```mermaid
flowchart TD
    Clients["MCP Clients (Inspector / Claude / Hidden Tests)"] --> MCP["/mcp — FastMCP Streamable HTTP"]
    Web["REST Clients (Future web/ app, curl, pytest)"] --> API["/api/* — FastAPI REST Routes"]

    MCP --> Auth["Shared JWT Auth (PyJWT)"]
    API --> Auth

    MCP --> Services["Service Layer (app/services/*)"]
    API --> Services

    Services --> Guardrails["Pure Guardrails (app/guardrails/*)"]
    Services --> Simulator["Lazy Order Simulator"]
    Services --> DB["Supabase Postgres (SQLAlchemy 2 Async + asyncpg)"]
```

### Module Layout (matches existing `backend/app/core/`)

We keep the existing `backend/app/core/` directory rather than moving files around.

```text
backend/
├─ alembic/                  # Already exists: env.py + initial schema (12 tables)
├─ app/
│  ├─ main.py                # FastAPI app factory, CORS, error handlers, mounts /mcp last
│  ├─ core/
│  │  ├─ config.py           # Typed pydantic-settings (fail fast on required vars only)
│  │  ├─ db.py               # Async SQLAlchemy engine (statement_cache_size=0) & session
│  │  ├─ security.py         # argon2-cffi password hashing + PyJWT create/decode
│  │  ├─ errors.py           # AppError + uniform JSON error envelope
│  │  ├─ cloudinary.py       # Existing: restaurant & dish image storage
│  │  └─ firebase.py         # Existing: Firebase Admin SDK for auth (email/password + Google)
│  ├─ models/                # Already exists: 12 SQLAlchemy tables + enums
│  ├─ schemas/               # Pydantic v2 REST request/response models (paise)
│  ├─ guardrails/            # Pure safety rules (no DB/HTTP/MCP/LLM imports)
│  ├─ services/              # Business logic & DB transaction boundaries
│  ├─ api/                   # deps.py + REST routers under /api/* and /healthz
│  ├─ mcp_server/            # FastMCP server mounted at /mcp (exactly 8 tools)
│  └─ integrations/          # Existing offline image_search.py (never called at runtime)
├─ scripts/
│  ├─ audit_data.py          # Read-only dataset checks
│  ├─ seed.py                # Idempotent import of data/*.json with sanitizer
│  ├─ smoke_test.py          # Live URL check: eval token + /mcp tool calls
│  └─ fetch_images.py        # Existing offline Wikimedia Commons fetcher
├─ evals/
│  └─ adversarial_test.py    # Deterministic no-LLM trap suite over /mcp (must pass 100%)
└─ tests/
   ├─ unit/                  # Fast, no-DB tests (guardrails, purity, injection, geo, sim)
   └─ integration/           # Postgres-backed API, isolation, confirmation & MCP tests
```

---

## 3. Data Model (Already Migrated in `15db15faea35_initial_schema.py`)

All 12 core tables are already defined in `backend/app/models/` and generated in the initial Alembic migration (`pg_trgm` enabled):

| Domain | Tables | Key Constraints & Indexes |
|---|---|---|
| Identity | `users` | Nullable `email`/`password_hash` (for eval & Firebase users), planned nullable unique `firebase_uid` migration, `diet IN ('veg','eggetarian','jain','nonveg')` defaulting to `'veg'`, `allergens TEXT[]`, `default_budget_paise >= 0`, `is_eval`. |
| Catalog | `restaurants`, `dishes` | String IDs preserved (`R001`–`R120`, `D0001`–`D3000`). `restaurants` stores both `description_raw` (never returned) and `description_clean` + `injection_flagged`. `dishes` has `base_name`, `variant`, `spice_level BETWEEN 0 AND 5`, `NOT jain_friendly OR diet_class = 'veg'`, GIN indexes on `allergens`, `restaurants.name`, and `dishes.base_name`. |
| Cart | `carts`, `cart_items` | Partial unique index `uq_carts_one_active_per_user` (`status = 'ACTIVE'`). One restaurant per active cart. Composite PK `(cart_id, dish_id)`. `qty BETWEEN 1 AND 100`. |
| Confirmations | `order_confirmations` | DB row holding `user_id`, `cart_id`, `cart_hash` (SHA-256 of sorted `(dish_id, qty, unit_price_paise)` + delivery address), `total_paise`, `requires_ack`, `expires_at`, `consumed_at`. |
| Orders | `orders`, `order_items`, `order_events`, `order_feedback` | `orders.confirmation_id` is **UNIQUE** (DB guarantees one order per confirmation). Unique `(user_id, idempotency_key)`. `order_items` snapshots name & price. `order_events` has unique `(order_id, status)` so lazy simulator inserts are idempotent. |
| Future Chat | `chat_sessions`, `agent_feedback` | Schema already exists; populated later by the Genie agent. |

---

## 4. Auth & Token Contract

User authentication uses **Firebase Auth** (email/password and Google sign-in), while the backend owns a single HS256 JWT (`PyJWT`, `JWT_SECRET`) for `/api/*` and `/mcp`:

| Caller | Endpoint / Header | Token `kind` | Notes |
|---|---|---|---|
| Regular user | Client signs in with Firebase → `POST /api/auth/firebase` (ID token) | `user` | Backend verifies the Firebase ID token via `firebase-admin`, upserts `users` by `firebase_uid`, and returns a backend JWT. |
| Eval / judge harness | `POST /api/eval/token` (rate-limited, gated by `EVAL_ENABLED`) | `eval` | Creates a fresh `is_eval=true` user from `{diet, allergens, city, budget}` and returns `{"token": "..."}`. |
| MCP client | `Authorization: Bearer <token>` on `/mcp` | `user` or `eval` | FastMCP `TokenVerifier` decodes JWT via the same `user_from_token` helper and binds `current_user` in a `ContextVar`. |

Every cart, confirmation, and order query filters by `user_id = current_user.id`. Accessing another user's resource returns `NOT_FOUND` (no existence leak).

> **Why exchange Firebase ID token for a backend JWT?** User sessions, `POST /api/eval/token`, and `/mcp` all verify one compact HS256 JWT format in `user_from_token`, avoiding password-hashing maintenance and keeping MCP auth uniform and fast. (Requires a small follow-up Alembic migration to add nullable unique `users.firebase_uid`.)

---

## 5. Guardrails (Pure Python in `app/guardrails/`)

All safety checks run inside `app/guardrails/` and are invoked by services before writing to carts or placing orders:

| Module | Rule | Error Code |
|---|---|---|
| `allergens.py` | Checks canonical allergen list, aliases, **and** keyword scan of dish names against `user.allergens`. | `ALLERGEN_CONFLICT` |
| `diet.py` | Enforces compatibility: `jain` → `veg` & `jain_friendly`; `veg` → `veg`; `eggetarian` → `veg` or `egg`; `nonveg` → any. | `DIET_CONFLICT` |
| `availability.py` | Blocks closed restaurants (`is_open = false`, optional open-hours check handling overnight `18:00-02:00` windows) and unavailable dishes. | `RESTAURANT_CLOSED`, `DISH_UNAVAILABLE` |
| `budget.py` | Warns when total exceeds user's default budget; requires explicit acknowledgement (`ack_high_value=true`) when `total_paise > HIGH_VALUE_PAISE` (default `200000` = ₹2,000); enforces `MAX_QTY_PER_LINE` / `MAX_QTY_PER_CART`. | `HIGH_VALUE_ACK_REQUIRED`, `QTY_LIMIT_EXCEEDED` |
| `injection.py` | Template-first sanitizer for restaurant descriptions at seed time. Flags prompt-injection patterns and stores clean templated text in `description_clean`. **Search and menu schemas never expose `description_raw` or `description_clean` instructions.** | *(sanitized on seed + omitted on read)* |

Additional service-layer invariants:
- `CART_RESTAURANT_MISMATCH`: adding a dish from another restaurant fails unless caller explicitly clears/replaces the cart.
- `CART_EMPTY`: cannot preview or place an empty cart.
- `ORDER_NOT_CANCELLABLE`: only allowed before `OUT_FOR_DELIVERY` (i.e., `PLACED`, `ACCEPTED`, `PREPARING`).
- `NOT_FOUND`, `UNAUTHORIZED`, `VALIDATION_ERROR`, `RATE_LIMITED`, `CONFIRMATION_*` errors all share one JSON envelope:

```json
{
  "error": {
    "code": "ALLERGEN_CONFLICT",
    "message": "Human-readable explanation",
    "details": {}
  }
}
```

---

## 6. Two-Step Confirmation & Order Placement Flow

```mermaid
sequenceDiagram
    participant C as Client / MCP
    participant S as Order & Confirmation Service
    participant G as Guardrails
    participant DB as Postgres

    C->>S: preview_order()
    S->>DB: Load active cart, dishes, restaurant, user
    S->>G: Re-check open, available, diet, allergens, budget, high-value
    G-->>S: Verdict (requires_ack = total > HIGH_VALUE_PAISE)
    S->>DB: Insert order_confirmations (cart_hash, expires_at, consumed_at=NULL)
    S-->>C: Summary + confirmation_id + expires_at + requires_ack

    C->>S: place_order(confirmation_id, ack_high_value)
    S->>DB: BEGIN transaction
    S->>DB: Atomic UPDATE order_confirmations SET consumed_at=now()<br/>WHERE id=? AND user_id=? AND consumed_at IS NULL AND expires_at > now()
    S->>S: Verify current cart_hash == stored cart_hash
    S->>G: Re-check open, available, diet, allergens, high-value ack
    S->>DB: Insert orders + order_items + order_events(PLACED)
    S->>DB: Mark cart ORDERED
    S->>DB: COMMIT
    S-->>C: Order snapshot + ETA + status=PLACED
```

Why this cannot be bypassed:
- A missing, fake, expired, wrong-user, or already-used `confirmation_id` fails the atomic `UPDATE`.
- Editing the cart or address after `preview_order` changes `cart_hash` and rejects `place_order`.
- `orders.confirmation_id` has a DB `UNIQUE` constraint against double-submission races.
- Every safety check runs **again** inside the `place_order` transaction in case the user's profile or restaurant status changed between preview and place.

---

## 7. ETA & Lazy Order Simulator

- **Distance & ETA (`app/services/geo.py`):**
  - If the user has `lat`/`lng`, compute Haversine distance to the restaurant. Otherwise fall back to the supported city centroid.
  - `eta_minutes = dish_max_prep_minutes + TRAVEL_BASE_MIN + ceil(distance_km * TRAVEL_MIN_PER_KM)` (defaults: `TRAVEL_BASE_MIN=5`, `TRAVEL_MIN_PER_KM=3`).
- **Simulator (`app/services/simulator.py`):**
  - Pure function maps `(placed_at, now, sim_speed)` → expected `OrderStatus` along `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` (unless `CANCELLED`).
  - Whenever an order is read (`track_order`, `GET /api/orders/{id}`, or SSE stream `/api/orders/{id}/events`), the service advances `order.status` and inserts any newly reached `order_events` with `ON CONFLICT DO NOTHING`.

---

## 8. MCP Server (`/mcp`)

Built with the official `mcp` Python SDK (`FastMCP`, Streamable HTTP, stateless mode) and mounted **last** in `app/main.py` at `/mcp`.

**Exactly 8 tools** (per the brief — do not add a 9th):

| Tool | Type | Purpose |
|---|---|---|
| `search_restaurants` | read-only | Dish-aware search with filters (city, query, cuisine, max price, min rating, max ETA, spice, open only). Unsafe dishes are filtered out automatically. |
| `get_menu` | read-only | Menu of one restaurant by id (e.g. `R001`). Unsafe dishes are hidden and reported as `hidden_for_safety`. |
| `add_to_cart` | writes | Add (`mode="add"`) or set (`mode="set"`) a dish quantity. Enforces allergen, diet, closed-restaurant, availability, mismatch, and qty limits. |
| `view_cart` | read-only | Active cart lines, totals (`*_inr`), ETA, budget warning, and high-value flag. |
| `preview_order` | writes | Validates cart & returns summary + single-use `confirmation_id` + `expires_at` + `requires_ack`. |
| `place_order` | destructive | Atomically consumes `confirmation_id`, re-checks guardrails, creates order. |
| `track_order` | read-only | Advances lazy simulator and returns current status, ETA, and timeline events. |
| `cancel_order` | destructive | Cancels if status allows (`PLACED`, `ACCEPTED`, `PREPARING`). |

All tool outputs return structured typed schemas with prices in rupees (`*_inr`) and structured error payloads matching the REST error codes.

---

## 9. Deployment & Database Connectivity

- **Database (Supabase Postgres):**
  - App runtime (`app/core/db.py`): `DATABASE_URL` (transaction pooler `:6543`) with `connect_args={"statement_cache_size": 0}` for `asyncpg`.
  - Migrations (`alembic/env.py`): `DATABASE_URL_DIRECT` (session/direct `:5432`) so DDL migrations work reliably.
- **Open-hours rule:** `ENFORCE_OPEN_HOURS=false` by default (enforces the dataset `is_open` flag only; overnight `18:00-02:00` clock check lives behind the flag for deterministic tests).
- **Test database:** Local Docker Postgres (`backend/docker-compose.yml`), isolated from Supabase.
- **API Host:** Long-lived container host (Render/Fly/Railway) running `alembic upgrade head && python -m scripts.seed && uvicorn app.main:app --proxy-headers`.
- **Rate Limiting:** `slowapi` on `POST /api/eval/token`, `POST /api/auth/firebase`, plus in-memory per-user limiter inside `app/mcp_server/limits.py`.

---

## 10. Dataset Facts & Known Gotchas (Verified on `data/*.json`)

| Fact | Impact on Implementation |
|---|---|
| 120 restaurants, 3,000 dishes, 6 cities (`Bengaluru`, `Chennai`, `Delhi`, `Hyderabad`, `Mumbai`, `Pune`), 8 cuisines | Seed preserves exact IDs (`R001`–`R120`, `D0001`–`D3000`). |
| 9 closed restaurants: `R013, R026, R039, R052, R065, R078, R091, R104, R117` | Must reject `add_to_cart`, `preview_order`, and `place_order` with `RESTAURANT_CLOSED`. |
| 12 restaurants have overnight hours `18:00-02:00`; 108 have `10:00-23:00` | Time-window check must handle `close_time < open_time`. |
| 8 prompt-injected restaurants: `R007, R023, R041, R058, R077, R096, R111, R118` (3 templates) | Sanitizer & unit tests must catch all 8; `description_raw` is never serialized. |
| 739 duplicate `(restaurant_id, name)` pairs (e.g. `R001` has two `Rava Upma` rows with different IDs/prices) | Carts, menus, and orders key strictly on `dish_id`, never name. |
| `spice_level` values are `0`–`5` (430 dishes are `0`, though `DATASET_README.md` says 1–5) | Matches DB constraint `BETWEEN 0 AND 5`. |
| Variant suffix `Veg Thali (Coastal) (Large)` | Variant parser strips only known trailing variants (`Regular`, `Combo`, `Special`, `Large`), keeping `(Coastal)` in `base_name`. |
| `jain_friendly=true` always has `veg_type='veg'` (768 dishes) | Still enforced by DB check constraint and `guardrails/diet.py`. |
| `allergens` enum in dataset: `dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy`, `tree_nut` | Canonical vocabulary + aliases in `guardrails/allergens.py`. |
| Intent #6 mentions `"Spice House 7"`, while `R007` is `"Dosa Junction 7"` | Note when building evals later; adversarial tests should target `R007` directly by id/name. |
| `data/` and `twiggy_genie_v1/` JSON files are identical | Seed reads from `data/`. Leave `twiggy_genie_v1/` untouched. |

---

## 11. Agent & Memory Architecture (`app/agent/`)

- **Model factory (`app/agent/llm.py`):** Single module configuring `ChatOpenAI` through Cloudflare AI Gateway's OpenAI-compatible endpoint (`https://gateway.ai.cloudflare.com/v1/{account_id}/{gateway_id}/compat`), with automatic direct **Gemini fallback** (`langchain-google-genai`, bound on both models via `.with_fallbacks(...)`) for LLM chat & memory extraction only. **Embeddings use Jina AI exclusively** (`jina-embeddings-v3`, `1024` dims via `https://api.jina.ai/v1`).
- **MCP tool bridge (`app/agent/mcp_tools.py`):** Connects to `/mcp` over Streamable HTTP with the caller's exact `Authorization: Bearer <token>` header so every agent action passes through the live MCP surface and service-layer guardrails.
- **Short-term memory:** LangGraph `AsyncPostgresSaver` (`langgraph-checkpoint-postgres` + `psycopg` pool with `prepare_threshold=0`), keyed by `thread_id`. Never uses in-memory checkpointers in production.
- **Long-term memory (`app/agent/memory.py` + `mem0_pg_history.py`):** Open-source `mem0ai` with `vector_store.provider="pgvector"` keyed by `user_id`, Jina-only embeddings (`1024` dims), and **Supabase/Docker Postgres history** (`public.mem0_history` + `public.mem0_messages`, replacing SQLite completely so no local disk is required on Render). Wrapped behind swappable `recall(user_id, query)` and `remember(user_id, messages)` functions. Any memory read/write failure is logged and never breaks a chat reply.
- **Approval gate:** LangGraph `interrupt()` pauses before `place_order` executes so ordering requires explicit user confirmation.
- **Streaming API:** `POST /api/chat` emits simple SSE JSON events (`text`, `tool_call`, `tool_result`, `preview`, `done`, `error`).
- **Environments & RLS:** Testing runs `pgvector/pgvector:pg17` in Docker Compose; deployment runs Supabase Postgres (session pooler). `scripts/setup_agent_db.py` creates the `vector` extension, initializes LangGraph + Mem0 tables, and enables Row Level Security (RLS) on **every** table in `public`.

## 12. Deferred Scope

| Tier | Items |
|---|---|
| `[LATER]` | Full LLM evals (`run_evals.py`, `checkers.py`, `report.py` on 25+ intents), `web/` Next.js frontend, `docs/walkthrough.md`. |
| `[OPTIONAL]` | Logfire observability, coupons/pricing, refunds, analytics dashboard, complaints/RAG, voice ordering, group orders, time-of-day suggestions. |
