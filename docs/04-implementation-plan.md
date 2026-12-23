# Twiggy Genie — Backend Implementation Plan (`[NOW]` Only)

Simple, one-thing-at-a-time plan to finish the **core backend (`[NOW]`)**.
Do **not** move to the next phase until the current phase's check passes.

---

## 0. Current State (Already Done vs Broken)

### Already implemented
- Problem statement & stack docs: `docs/01-problem-statement.md`, `docs/02-tech-stack.md`, `docs/PROJECT_TREE.md`
- Dataset & images: `data/` (120 restaurants, 3,000 dishes, 40 intents, `images.json`), `images/`, `backend/scripts/fetch_images.py`, `backend/app/integrations/image_search.py`
- SQLAlchemy models (all 12 tables): `backend/app/models/{base,user,catalog,cart,order,confirmation,chat,__init__}.py`
- Initial Alembic migration: `backend/alembic/versions/15db15faea35_initial_schema.py`

### Broken / mismatched right now (fix in Phase 1)
1. `backend/app/main.py` imports `from app.core.database` (file is actually `app/core/db.py`).
2. `backend/app/core/db.py` uses sync `psycopg_pool` (not in `pyproject.toml`) instead of async SQLAlchemy + `asyncpg` with `statement_cache_size=0`.
3. `backend/app/core/config.py` requires Cloudinary and Cloudflare env vars unconditionally at startup, and uses `supabase_database_url` instead of `database_url` + `database_url_direct`.
4. `backend/pyproject.toml` is missing required `[NOW]` dependencies: `mcp`, `pyjwt`, `firebase-admin`, `slowapi`, and dev deps (`pytest`, `pytest-asyncio`, `hypothesis`, `ruff`, `mypy`).
5. `backend/app/core/firebase.py` currently points to a hardcoded placeholder `"path/to/serviceAccountKey.json"` — wire it to settings/env (`FIREBASE_CREDENTIALS_PATH` or `FIREBASE_SERVICE_ACCOUNT_JSON`) in Phase 1.

---

## 1. `[NOW]` Implementation Phases (One Thing at a Time)

### Phase 1 — Fix Foundation (Config, Async DB, Firebase, Security, Errors, Health)
**Goal:** App boots cleanly, connects to Postgres via async SQLAlchemy, initializes Firebase safely, and runs migrations.
- **Remove (approved):** `backend/requirements.txt` (use `pyproject.toml` + `uv` only).
- **Update:** `backend/pyproject.toml` (add `mcp`, `pyjwt`, `firebase-admin`, `slowapi`; dev group: `pytest`, `pytest-asyncio`, `hypothesis`, `ruff`, `mypy`).
- **Update:** `backend/app/core/config.py` (switch to `database_url` + `database_url_direct`; make Cloudinary/Cloudflare/Firebase creds optional with safe defaults so unit tests & CI boot cleanly; add `jwt_ttl_seconds`, `confirm_ttl_seconds`, `high_value_paise`, `eval_enabled`, `enforce_open_hours=false`, `sim_speed`, `firebase_credentials_path`, etc.).
- **Update:** `backend/app/core/db.py` (async engine with `statement_cache_size=0`, `async_sessionmaker`, `session_scope()`).
- **Update:** `backend/app/core/firebase.py` (lazy-init Firebase Admin from `settings`, plus `verify_firebase_id_token()` helper; no hardcoded path).
- **Update:** `backend/alembic/env.py` (read `database_url_direct`).
- **Create:** `backend/docker-compose.yml` (local Postgres for pytest integration tests).
- **Add migration:** `add_firebase_uid` (adds nullable unique `users.firebase_uid` column).
- **Create:** `backend/app/core/security.py` (`PyJWT` create/decode for `user` and `eval` tokens).
- **Create:** `backend/app/core/errors.py` (`AppError`, uniform error envelope handlers).
- **Update:** `backend/app/main.py` (fix broken import, add lifespan, CORS, error handlers, register `/healthz` and `/api/health`).
- **Create:** `backend/app/api/__init__.py`, `backend/app/api/routes/__init__.py`, `backend/app/api/routes/health.py`.
- **Done when:** `uv run uvicorn app.main:app` starts and `GET /healthz` + `GET /api/health` return `200 OK`.

---

### Phase 2 — Pure Guardrails Module
**Goal:** Build all deterministic safety rules with zero DB/HTTP/MCP/LLM imports.
- **Create:** `backend/app/guardrails/`:
  - `codes.py` (`ErrorCode` enum + HTTP status mapping)
  - `types.py` (frozen dataclasses: `UserFacts`, `DishFacts`, `RestaurantFacts`, `Verdict`)
  - `allergens.py` (canonical list, aliases, keyword scan on dish name)
  - `diet.py` (`veg`, `jain`, `eggetarian`, `nonveg` rules)
  - `availability.py` (open flag, optional overnight hours `18:00-02:00`, dish availability)
  - `budget.py` (budget warning, `HIGH_VALUE_PAISE` ack flag, qty limits)
  - `injection.py` (template-first sanitizer + prompt-injection detector)
  - `__init__.py` (`dish_safety_verdict` + re-exports)
- **Create tests:** `backend/tests/unit/test_guardrails.py`, `test_guardrails_purity.py`, `test_injection.py`.
- **Done when:** `uv run pytest tests/unit` passes (including all 8 flagged restaurants in `data/restaurants.json` and the purity check).

---

### Phase 3 — Audit & Seed Dataset
**Goal:** Load all 120 restaurants and 3,000 dishes idempotently with sanitized descriptions and clean variant parsing.
- **Create:** `backend/scripts/audit_data.py` (read-only checks: counts, IDs, `jain_friendly => veg`, `is_open=false`, injection count, duplicate `(restaurant_id, name)` count).
- **Create:** `backend/scripts/seed.py` (reads `data/restaurants.json`, `data/dishes.json`, optionally `data/images.json`; preserves `R001`–`R120` & `D0001`–`D3000`; peels only trailing `(Regular|Combo|Special|Large)` so `Veg Thali (Coastal)` stays intact; runs `injection.py` sanitizer; safe to re-run; exposes `seed_all()` for tests).
- **Create test:** `backend/tests/integration/test_seed.py` (counts, 9 closed, 8 injection-flagged, variant check, idempotent re-run).
- **Done when:** Running `seed.py` twice leaves exactly 120 restaurants and 3,000 dishes with 8 flagged rows and `test_seed.py` passes.

---

### Phase 4 — Shared Schemas & Geo/Facts Helpers
**Goal:** Define REST Pydantic models (in paise) and helpers shared across services.
- **Create:** `backend/app/schemas/{__init__,common,auth,profile,restaurant,menu,cart,order}.py`.
  - Double-check: restaurant/menu schemas **never** include `description_raw`.
- **Create:** `backend/app/services/{__init__,geo,facts}.py` (Haversine, city centroids/aliases, ETA formula, ORM → guardrail dataclass adapters).
- **Create tests:** `backend/tests/unit/test_money.py`, `test_geo.py`.
- **Done when:** Unit tests pass for paise/rupee conversion, distance, ETA, and city aliases.

---

### Phase 5 — Auth (Firebase → Backend JWT), Profile & Eval Token
**Goal:** Users sign in with Firebase (email/password or Google), edit their profile, and judges can mint an isolated eval token matching the brief contract.
- **Create:** `backend/app/services/auth_service.py` (verify Firebase ID token, upsert user by `firebase_uid`, mint backend JWT; create fresh eval user).
- **Create:** `backend/app/services/profile_service.py`.
- **Create:** `backend/app/api/deps.py` (`get_session`, `user_from_token`, `get_current_user` — reused later by `/mcp`).
- **Create:** `backend/app/api/routes/{auth,profile,eval}.py`.
  - Auth endpoint: `POST /api/auth/firebase` (exchanges verified Firebase ID token for backend HS256 JWT; mocked verifier in tests).
  - Contract check: `POST /api/eval/token` accepts `{diet, allergens, city, budget}`, creates a **fresh** user, returns `{"token": "..."}`, gated by `EVAL_ENABLED`, rate-limited with `slowapi`.
- **Create test:** `backend/tests/integration/test_auth_api.py`.
- **Done when:** Firebase exchange (mocked), user upsert, profile update, bad/expired token rejection, and `POST /api/eval/token` all pass.

---

### Phase 6 — Restaurant Search & Menu
**Goal:** Dish-aware search and safe menu browsing.
- **Create:** `backend/app/services/restaurant_service.py` (filters: city, query/trigram fuzzy match, cuisine, max price, min rating, max ETA, spice, open-only; hides unsafe dishes; closed restaurants sorted last).
- **Create:** `backend/app/services/menu_service.py` (returns safe dishes for one restaurant + `hidden_for_safety` count).
- **Create:** `backend/app/api/routes/{restaurants,menu}.py`.
- **Create test:** `backend/tests/integration/test_restaurants_api.py` (filters, ETA, closed-last, no injected text in responses).
- **Done when:** Search and `GET /api/restaurants/R001/menu` respect user diet/allergens and leak zero prompt injections.

---

### Phase 7 — Cart Service & Routes
**Goal:** One isolated active cart per user with every guardrail enforced on write.
- **Create:** `backend/app/services/cart_service.py` (get, add/set qty, remove, clear; enforces allergen, diet, closed restaurant, dish availability, single-restaurant mismatch, qty limits; re-validates on read).
- **Create:** `backend/app/api/routes/cart.py`.
- **Create test:** `backend/tests/integration/test_cart_api.py` (allergen/diet/closed refusals, mismatch, qty caps, isolation).
- **Done when:** Unsafe dishes can never enter a user's cart through any endpoint.

---

### Phase 8 — Confirmation, Orders, Lazy Simulator & SSE
**Goal:** Enforce preview → confirm → place_order atomically, compute lifecycle lazily, and allow valid cancellations.
- **Create:** `backend/app/services/simulator.py` (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` computed from `placed_at` + `SIM_SPEED`).
- **Create:** `backend/app/services/confirmation_service.py` (cart hash, `preview_order`, atomic single-use consume).
- **Create:** `backend/app/services/order_service.py` (transactional `place_order` with guardrail re-check, `track_order`, `list_orders`, `cancel_order`).
- **Create:** `backend/app/api/routes/orders.py` (includes `GET /api/orders/{id}/events` SSE stream).
- **Create tests:** `tests/unit/test_simulator.py`, `tests/integration/test_confirmation.py`, `test_orders_api.py`, `test_isolation.py`.
- **Done when:** Reuse, expiry, wrong user, cart changed after preview, missing high-value ack, and concurrent double-place all fail safely; simulator advances and cancel rules hold; User A cannot touch User B's data.

---

### Phase 9 — MCP Server (`/mcp`, Exact 8 Tools)
**Goal:** Expose the exact 8 MCP tools over Streamable HTTP with Bearer JWT auth.
- **Create:** `backend/app/mcp_server/`:
  - `auth.py` (`TokenVerifier` decoding JWT + `ContextVar` for current user)
  - `limits.py` (per-user in-memory rate limiter)
  - `runtime.py` (shared tool wrapper: session, limiter, error envelope, timing)
  - `schemas.py` (typed tool inputs/outputs in rupees `*_inr` + mappers)
  - `tools/restaurant_tools.py` (`search_restaurants`)
  - `tools/menu_tools.py` (`get_menu`)
  - `tools/cart_tools.py` (`add_to_cart`, `view_cart`)
  - `tools/order_tools.py` (`preview_order`, `place_order`, `track_order`, `cancel_order`)
  - `server.py` (FastMCP app, mounted **last** at `/mcp` in `main.py`)
- **Create:** `backend/docs/MCP_TOOLS.md` (tool table, error codes, Inspector/Claude setup).
- **Create test:** `backend/tests/integration/test_mcp.py` (connect with a real MCP client, verify exact 8 tool names, auth, structured errors, full order flow).
- **Done when:** Real MCP client + MCP Inspector connect with an eval token and run all 8 tools end to end.

---

### Phase 10 — Adversarial Suite, Docker, CI & Live Deploy
**Goal:** Prove safety deterministically, automate checks, and ship a live `/mcp` URL.
- **Create:** `backend/evals/adversarial_test.py` (no-LLM trap suite over `/mcp`: allergen, diet, closed restaurant, fake/reused/expired/tampered confirmation, high-value > ₹2,000 ack, cross-user isolation, all 8 injected restaurants).
- **Create:** `backend/scripts/smoke_test.py` (eval token + `/mcp` against a live URL).
- **Create:** `backend/Dockerfile`, `backend/.dockerignore`, `render.yaml`, `.github/workflows/ci.yml`.
- **Update:** `backend/README.md` (backend quickstart).
- **Done when:** `ruff`, `mypy`, `pytest`, and `adversarial_test.py` pass 100% in CI, and `smoke_test.py` passes against the live deployed URL.

---

## 2. What to Implement Next (Priority Order)

### Right now — Backend `[NOW]` (this plan)
1. Phase 1: Fix config, async DB, security, errors, health
2. Phase 2: Pure guardrails + unit tests
3. Phase 3: `audit_data.py` + `seed.py`
4. Phase 4: Schemas + geo/facts helpers
5. Phase 5: Auth, profile, `POST /api/eval/token`
6. Phase 6: Search & menu APIs
7. Phase 7: Cart API with guardrails
8. Phase 8: Preview, confirmation, orders, lazy simulator & SSE
9. Phase 9: Remote `/mcp` server (exact 8 tools)
10. Phase 10: Adversarial suite, Docker, CI & live deploy

### Completed Backend Phases + Agent Layer
1. **Genie ordering agent** (`backend/app/agent/`): **LangGraph** + `AsyncPostgresSaver` (`thread_id`), open-source **Mem0 (`mem0ai`) + `pgvector`** (`user_id`, persistent `history_db_path`, swappable `recall()` / `remember()`), **Cloudflare AI Gateway only** (`langchain-openai`), calling the exact 8 tools over **`/mcp`**, `interrupt()` approval gate before `place_order`, `POST /api/chat` simple SSE JSON events, `pgvector/pgvector:pg17` Docker Compose, and `scripts/setup_agent_db.py` (enabling `vector` extension + Supabase RLS on every `public` table).
2. **Full agent evals** (`backend/evals/run_evals.py`, `checkers.py`, `report.py` on 25+ intents from `data/intents.json`, results written to root `README.md`).
3. **Frontend** (`web/` Next.js App Router app: auth, profile onboarding, Genie chat with tool trace + live cart, restaurant/menu pages, order tracking, MCP connect page).
4. **Root `README.md` & `docs/walkthrough.md`** (setup, eval token instructions, eval numbers, 1 failure + fix, answers to the 3 walkthrough questions).

### Only if time remains — `[OPTIONAL]`
- Logfire tracing, `/api/stats/guardrails`
- Preference memory ("your usual")
- Coupons/pricing, refunds, analytics overview, order/agent feedback
- LangGraph support complaint workflow + pgvector policy RAG
- One bonus feature (voice ordering, Hinglish, group orders, or time-of-day suggestions)

---

## 3. Confirmed Decisions

- **Auth:** Firebase Auth (email/password & Google) + `firebase-admin` — keep `backend/app/core/firebase.py`. Clients exchange their Firebase ID token at `POST /api/auth/firebase` for a backend HS256 JWT (`PyJWT`), so REST, `POST /api/eval/token`, and `/mcp` all share one token format.
- **Database env vars:** `DATABASE_URL` (pooler, runtime) + `DATABASE_URL_DIRECT` (direct, Alembic migrations).
- **Open hours:** `ENFORCE_OPEN_HOURS=false` by default (enforce `is_open` flag only; clock check behind flag).
- **Test database:** Local Docker Postgres (`backend/docker-compose.yml`), isolated from Supabase.
- **Images:** Cloudinary — keep `backend/app/core/cloudinary.py`.
- **Dependencies:** Use `backend/pyproject.toml` + `uv` only; remove `backend/requirements.txt` in Phase 1 (approved).
- **Keep untouched:** `twiggy_genie_v1/`, `create_structure.py`, and `uv.lock` in `backend/.gitignore`.
