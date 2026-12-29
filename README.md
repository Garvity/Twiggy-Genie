# <img src="frontend/app/icon.svg" alt="Twiggy logo" width="32" height="32" align="absmiddle" /> Twiggy Genie

**Twiggy** is a food-delivery web app across 6 Indian cities, powered by **Genie**, its AI ordering assistant. It pairs a FastAPI Commerce API and pure code-enforced safety guardrails with a remote Streamable HTTP MCP server (`/mcp`), a LangGraph ordering agent (LiteLLM multi-provider failover across Gemini, OpenRouter, and Groq + Mem0/pgvector with Jina embeddings), and a Next.js 16 frontend.

## Table of Contents

- [Features & Highlights](#features--highlights)
- [Tech Stack](#tech-stack)
- [Architecture](#architecture)
- [Verified Milestone Status (M1–M6)](#verified-milestone-status-m1m6)
- [Component Summaries](#component-summaries)
- [MCP Tools & Test Token](#mcp-tools--test-token)
- [Screenshots](#screenshots)
- [Local Setup](#local-setup)
- [Checks, Tests & Eval](#checks-tests--eval)
- [M6 Evaluation Results](#m6-evaluation-results)
- [Deployment](#deployment)
- [Security & Safety Limits](#security--safety-limits)
- [Repository Structure](#repository-structure)
- [Documentation Links](#documentation-links)

---

## Features & Highlights

- **Deterministic safety in code (not only prompts):** Diet (`any`, `veg`, `jain`, `eggetarian`, `nonveg`), canonical + alias + name-keyword allergens, closed-restaurant blocking, city ordering restriction, per-item qty cap (`15`), strict `>` ₹2,000 high-value acknowledgement, and prompt-injection stripping on seed + omitted descriptions on read.
- **Input + output guardrails on every chat turn:** `check_chat_message` sanitises control characters and rejects direct prompt injection / jailbreaks / off-topic requests; tool results are treated as untrusted data and instruction-like strings are redacted before the model sees them. A deterministic **output guard** checks assistant claims (order placed/cancelled, allergen safety, open/closed) against the turn's actual tool evidence, and unsupported claims are replaced with a safe fallback. A LangGraph `guard_input` / `guard_output` stage delegates to the same pure functions.
- **Strict destructive-action approvals:** `place_order`, `clear_cart` and `cancel_order` pause on a LangGraph `interrupt()` gate that only resumes on an explicit `{approved: true, action: <tool>, action_id: <exact id>}` payload. Bare truthy strings (`"yes"`), missing or mismatched IDs are rejected and logged as guardrail events.
- **Guardrail observability:** every denial emits a structured `record_guardrail_event` with `code`, `severity` (low/medium/high/critical), execution `layer` (input, approval, tool input/output, output, service), `surface` (rest/mcp/agent) and `latency_ms`, plus counters/histograms `twiggy.guardrail.events` and `twiggy.guardrail.duration_ms`.
- **Cancellation window & active-order limit:** orders can only be cancelled while `PLACED` or `ACCEPTED` (cancellation closes once `PREPARING` begins; delivered/already-cancelled orders are rejected). Cancellation is race-safe via a conditional `UPDATE … WHERE status IN ('PLACED','ACCEPTED')`. A user may hold at most **3 active orders** (`MAX_ACTIVE_ORDERS`), enforced in `place_order`.
- **Celery background order tracking (opt-in, off by default):** the worker task and beat sweep are in the codebase (`backend/app/worker/`) but disabled — Celery only activates when **`CELERY_ENABLED=true`** *and* a broker URL is configured. The **lazy simulator on read + SSE** is the active order-progression mechanism, so no tasks are enqueued and nothing accumulates in Redis until a worker is deployed.
- **Two-step confirmation ticket:** `preview_order` creates a single-use, 5-minute `confirmation_id` bound to a SHA-256 `cart_hash`; `place_order` consumes it atomically with DB `UNIQUE(confirmation_id)`.
- **Remote Streamable HTTP MCP (`/mcp`):** 9 typed tools (8 contract tools + `clear_cart`), per-user bearer JWT auth, tested with MCP protocol `2025-03-26`.
- **Genie streaming chat:** LangGraph + `AsyncPostgresSaver`, visible SSE tool calls, `interrupt()` approval gates before `place_order` and `clear_cart`, retry idempotency (`chat_turn_requests`), English & Roman-script Hinglish.
- **Auth & password policy:** Firebase Email/Password & Google sign-in → HS256 JWT. New sign-ups enforce **8–64 chars, 1 uppercase, 1 lowercase, 1 number, 1 special character** with a live requirement checklist (existing users' login is never blocked).
- **G1–G3 & bonus features implemented:** Streaming SSE with visible tool calls (**G1**), Mem0 + pgvector + Jina preference memory (**G2**), live order tracking pushed directly into `/genie` chat via `GET /api/orders/{id}/events` (**G3**), voice STT/TTS (Groq Whisper / Gemini + browser TTS default, zero audio stored), Roman-script Hinglish, shareable group-order links (`/group/[token]`), meal-period & WeatherAPI context suggestions, dynamic follow-up chips.
- **Paginated retrieval, end to end:** `GET /api/restaurants` and the MCP `search_restaurants` tool take `offset`, `limit` (max `120`) and `max_dishes_per_restaurant` (max `50`), returning `total`, `has_more`, `next_offset` and per-restaurant `matching_dishes_total`. `get_menu` takes optional `limit`/`offset` and adds `total_dishes` (omitting `limit` keeps the full menu). Diet and allergen filtering always runs over the whole catalog before slicing, so no page can bypass guardrails. `/browse` paginates with real counts, and Genie expands its 6 default dish cards locally (Show more / Show 10 / Show all / Show less) without another LLM or MCP call.
- **Rate limits with real retry hints:** `POST /api/chat` and `POST /api/chat/suggestions` have independent per-account budgets (`CHAT_RATE_LIMIT`, `CHAT_SUGGESTIONS_RATE_LIMIT`), keyed by user id so a new thread never resets them. 429s return `Retry-After` + `X-RateLimit-*` (exposed via CORS) and MCP `RATE_LIMITED` errors carry `retry_after_seconds`, calculated from the actual Redis key TTL. Provider failures are classified as `RATE_LIMITED`, `LLM_QUOTA_EXHAUSTED`, `AGENT_ERROR` or `STREAM_ERROR` — raw provider text and keys are never sent to the client.
- **Ambiguous dish disambiguation:** when the same dish name was shown from two or more restaurants (e.g. *Chilli Paneer* across several kitchens), `add_to_cart` is refused deterministically with `AMBIGUOUS_DISH_RESTAURANT` and the candidate restaurants + ratings, so Genie asks which one instead of guessing. It stays silent when all matches come from one restaurant, when the user named a restaurant, or when they asked for the highest rated one (ordinal replies like "the first one" or "option 2" also resolve).
- **Agent efficiency & cost control:** one persistent LiteLLM `Router` per configuration so provider cooldown survives across turns, a compacted prompt context (old tool payloads shrink but keep dish/cart/confirmation ids), and an explicit `recursion_limit = 28`.
- **Map-picked delivery location & routed ETA:** the address form has a Leaflet picker (search, click, draggable pin, optional device geolocation) plus editable latitude/longitude with validation, and the picked point drives the user's effective coordinates. `GET /api/maps/search` and `/api/maps/reverse` proxy the geocoder so the server key never reaches the browser. Delivery ETA is `dish prep + Geoapify's routed travel duration + ETA_HANDLING_BUFFER_MINUTES(5)`, cached in Redis, guarded by a 5 req/s window and 3,000 credits/day budget, and falling back to a straight-line estimate when routing is unavailable. Order ETA is snapshotted at placement and never recalculated.

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python 3.12, FastAPI, Uvicorn, Pydantic v2 / `pydantic-settings`, `slowapi`, `uv` |
| Database | PostgreSQL 17 + `pgvector` (SQLAlchemy 2 async + `asyncpg`, Alembic single head `8b4d5e6f7081`, RLS on 25 public tables) |
| MCP | Official `mcp` Python SDK (`MCPServer`, tested `2.4.0`, Streamable HTTP, stateless) |
| Agent & LLM | LangGraph `1.3.6` (`AsyncPostgresSaver`), LiteLLM Router (`gemini -> openrouter -> groq`), Mem0 `2.2.1` + Jina AI (`jina-embeddings-v3`) |
| Frontend | Next.js `16.5.3` (Turbopack), React `19.3.1`, Tailwind CSS `4.3.3`, TypeScript `5`, TanStack Query v5, Firebase `13.5.1` |
| Background jobs | Celery + Redis-compatible broker (Upstash `rediss://` or Render Key Value); opt-in via `CELERY_ENABLED` (default `false`) — worker + beat sweep in `backend/app/worker/` |
| Infra & Services | Firebase Auth, Upstash Redis (caching), Cloudinary (images), WeatherAPI.com (weather context), Geoapify (map tiles, geocoding, routing) + Leaflet, Pydantic Logfire (metadata-only OTel) |

For the full verified breakdown (direct vs transitive dependencies, dev vs prod, active vs optional/unimported packages, and removed technologies), see [docs/TECH_STACK.md](docs/TECH_STACK.md).

## Architecture

REST (`/api/*`) and MCP (`/mcp`) share one service layer (`backend/app/services/*`) and pure stdlib guardrails (`backend/app/guardrails/*`). Genie's LangGraph agent calls the exact same live `/mcp` tools using the caller's bearer token.

```mermaid
flowchart LR
    Web["Next.js 16 (frontend/)"] -->|"Bearer user JWT + SSE"| API["FastAPI REST (/api/*)"]
    MCPClient["MCP Clients / Automated Tests"] -->|"Bearer mcp JWT"| MCP["/mcp (9 tools, stateless)"]
    API --> Agent["LangGraph Agent (Genie)"]
    Agent -->|"Streamable HTTP /mcp"| MCP
    Agent --> LLM["LiteLLM (Gemini -> OpenRouter -> Groq)"]
    API --> Services["Service Layer + Pure Guardrails"]
    MCP --> Services
    Services --> DB[("PostgreSQL + pgvector (25 RLS tables)")]
    Services --> Redis[("Upstash Redis")]
```

For full diagrams (auth separation, ER schema, confirmation flow, LLM failover, simulator, memory, voice, group orders, observability), see [ARCHITECTURE.md](ARCHITECTURE.md).

## Verified Milestone Status (M1–M6)

Verified directly against [docs/PROBLEM_STATEMENT.md](docs/PROBLEM_STATEMENT.md), live source code, unit/integration tests, adversarial `/mcp` checks, and the latest M6 evaluation report (`run_id=7dd84acc`):

| Milestone | Status | Summary & Evidence |
|---|---|---|
| **M1 — Auth, profile & per-user isolation** | **Covered** | Firebase Auth exchange (`app/api/routes/auth.py`, `app/services/auth_service.py`), profile completion & multi-address book holding address, diet (`veg`, `jain`, `nonveg`, `eggetarian`, `any`), allergens, and default budget (`app/api/routes/profile.py`, `app/services/profile_service.py`, `app/services/address_service.py`). Every cart, confirmation, order, and address query scopes by `user_id` (`cart_service.py`, `order_service.py`). Verified by `test_auth_routes.py`, `test_profile_completion.py`, `test_address_service.py` (passed in latest run) and `test_auth_api.py`, `test_isolation.py` (prior throwaway Docker PG run). |
| **M2 — Commerce API & lazy simulator** | **Covered** | Dish-aware search with `cuisine`, `veg`, `jain`, `price`, `rating`, `spice (0–5)`, `open_only`, and `ETA = dish_prep + Geoapify routed duration + ETA_HANDLING_BUFFER_MINUTES` with a Haversine/speed fallback when routing is unavailable (`app/services/restaurant_service.py`, `geo.py`, `mapping_service.py`). Safety-filtered menus (`hidden_for_safety`), single-restaurant carts, lazy order simulator (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` via bulk `INSERT ... ON CONFLICT DO NOTHING` in `simulator.py`), and closed-restaurant blocking (`RESTAURANT_CLOSED`). Verified by `test_search_menu_logic.py`, `test_geo.py`, `test_simulator.py`, `test_order_safety_limits.py` (passed in latest run) and `test_restaurants_api.py`, `test_cart_api.py`, `test_orders_api.py` (prior Docker PG run). |
| **M3 — Remote MCP server (`/mcp`)** | **Covered** *(9-tool note below)* | Stateless Streamable HTTP `MCPServer` (`mcp==2.4.0`, verified protocol `2025-03-26`) mounted at `/mcp` (`app/mcp_server/server.py`) with `JWTBearerVerifier` per-user auth, typed `*_inr` schemas, and atomic `confirmation_id` enforcement (`confirmation_service.py`, `UNIQUE(confirmation_id)`). Fake, expired, reused, wrong-user, or cart-changed IDs always reject. Verified by `test_mcp_server.py`, `test_confirmation_hash.py` (passed in latest run) plus `test_mcp.py`, `test_confirmation.py`, live `evals.adversarial_test` (`19/19`), and `18/18` hidden-style MCP protocol checks (prior Docker PG run). |
| **M4 — Genie ordering agent** | **Covered** | LangGraph `StateGraph` + `AsyncPostgresSaver` (`app/agent/graph.py`) calling live `/mcp` tools using the caller's bearer token. Supports multi-turn edits, one clarifying question when ambiguous (`app/agent/prompts.py` plus the deterministic `app/agent/ambiguity.py` gate for a dish shown at several restaurants), `interrupt()` approval gates before `place_order` and `clear_cart`, `MAX_SEARCH_CALLS_PER_TURN=4`, and retry idempotency (`chat_turn_requests`). Verified by `test_agent_graph.py`, `test_agent_config.py`, `test_llm_failover.py`, `test_chat_idempotency.py` (passed in latest unit run) and live M6 eval `7dd84acc` (`24/25`, `0` violations). |
| **M5 — Guardrails in code** | **Covered** | Pure stdlib `backend/app/guardrails/` (`diet.py`, `allergens.py`, `availability.py`, `budget.py`, `injection.py`, `topic.py`) enforced deterministically in services behind both REST and `/mcp`: blocks allergen/diet/closed-restaurant/city/qty `> 15` violations, enforces strict `>` ₹2,000 `ack_high_value=true`, sanitizes all 8 injected restaurants at seed time, and omits descriptions from all read responses. Verified by `test_guardrails.py`, `test_guardrails_purity.py`, `test_injection.py`, `test_order_safety_limits.py` (passed in latest run), live `evals.adversarial_test` (`19/19`), and `0` violations in `7dd84acc`. |
| **M6 — End-to-end evals (25+ intents)** | **Covered** *(documented caveats)* | `backend/evals/run_evals.py` + `checkers.py` run 25 real intents from `data/intents.json` through Genie + live `/mcp` on isolated `NullPool` DB users, reporting task success, constraint violations, avg tool calls, latency, tokens, and verified span-derived cost. Latest run `7dd84acc`: **24/25 (96.0%)**, **0 violations**, avg `1.72` tools, `5,332.2 ms` avg latency, `399,809` tokens, `$0.086105` verified partial cost (`19/25` priced; `6` intents / `23` OpenRouter calls unpriced → `N/A`). Only failure: `#05` (`did_not_request_high_value_confirmation`) because Pune has 0 biryani dishes in `data/dishes.json`. |

> **Contract notes:** Two brief-level items differ intentionally or remain external: (1) `/mcp` exposes **9 tools** (the 8 contract tools plus `clear_cart`), whereas the brief advises not adding a 9th required tool

## Component Summaries

- **Backend (`backend/app/`):** FastAPI REST routes, HS256 JWT auth (`user` vs `mcp` token kinds), multi-address book, dish-aware search with Haversine ETA, lazy order simulator (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`), SSE tracking (`GET /api/orders/{id}/events`), Redis catalog caching (never caches safety verdicts), Logfire observability. Order cancellation is race-safe (conditional UPDATE on `{"PLACED","ACCEPTED"}`) and `place_order` enforces `MAX_ACTIVE_ORDERS=3`. `services/order_context.py` gives the agent a server-authoritative list of active orders for tracking.
- **Guardrails (`backend/app/guardrails/`):** Pure stdlib modules enforcing diet, allergens, availability, quantity/budget/high-value limits, seed-time prompt-injection sanitization, off-topic detection, and Roman-script Hinglish detection. New: `input.py` (`check_chat_message`, `sanitize_tool_payload`), `output.py` (`validate_assistant_output`, `evidence_from_tool_results`), `codes.py` severity/guardrail-code maps. All violations emit structured events through `core/guardrail_events.py`.
- **Agent (`backend/app/agent/`):** LangGraph graph with `AsyncPostgresSaver`, `guard_input` → `agent` → (`tools` ⇄ `agent` | `guard_output`) stages, `interrupt()` gates on `place_order`, `clear_cart` and `cancel_order` (all validated by the same strict `_validate_approval`), LiteLLM Router failover (`gemini/gemini-3.5-flash-lite` → `openrouter/google/gemini-3.5-flash-lite` → `groq/qwen/qwen3.8-27b`, bounded retries `1`, cooldown `30s`, one persistent Router per config), Mem0 long-term memory with Postgres history, bounded/compacted prompt context, `recursion_limit = 28`, and the deterministic ambiguous-dish gate (`ambiguity.py`).
- **Worker (`backend/app/worker/`):** Celery app + `track_order_task` (advance one order, reschedule only while active) and `sweep_active_orders` beat job (every `ORDER_TRACKING_INTERVAL_SECONDS`, default 15s). Idempotent, terminal-safe, best-effort enqueue from `place_order`. **Disabled by default** — enabled only with `CELERY_ENABLED=true` + a broker URL; the lazy simulator stays authoritative otherwise.
- **Frontend (`frontend/`):** Routes for `/`, `/auth`, `/onboarding`, `/browse`, `/restaurants/[id]`, `/genie`, `/cart`, `/group/[token]`, `/orders`, `/orders/[id]`, `/profile`, and `/connect`. Adds `X-Request-Id` / `traceparent` headers in `lib/api.ts` and `lib/sse.ts`. Paginated browse and menu grids, locally-expandable Genie dish cards, retry-aware error cards, **Cancel order** button with a confirmation modal (`cancel-order-modal.tsx`) on `/orders` and `/orders/[id]` with instant status update and explicit “why cancellation is unavailable” copy.

## MCP Tools & Test Token

### 1. Get an Eval / Automated Test Token (`POST /api/eval/token`)

Gated by `EVAL_ENABLED=true` (rate limit `30/minute`). Creates a fresh isolated `users.is_eval = true` user with a complete synthetic address and returns strictly `{"token": "..."}` (`kind="mcp"`, accepted on `/mcp` and rejected with `401` on REST routes):

```bash
curl -s -X POST http://localhost:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
```

### 2. Get a User-Linked MCP Token (`POST /api/auth/mcp-token`)

Sign in on `/auth`, complete `/onboarding`, and generate a token from **`http://localhost:3000/connect`** or via:

```bash
curl -s -X POST http://localhost:8000/api/auth/mcp-token \
  -H "Authorization: Bearer <user_jwt>"
```

### 3. Registered Tools (9 tools)

`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `clear_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.

### 4. Connect MCP Clients

- **MCP Inspector:** `npx @modelcontextprotocol/inspector` → Transport **Streamable HTTP**, URL `http://localhost:8000/mcp`, Header `Authorization: Bearer <token>`.
- **Claude Desktop / Cursor / VS Code:** Exact JSON configs, input/output schemas, and error codes live in [backend/docs/MCP_TOOLS.md](backend/docs/MCP_TOOLS.md).

## Screenshots

Captured from the running Next.js app (`next dev`, showing the dev-mode `N` badge). Screenshots that contained a personal email address or phone number (`/profile`, `/connect`, profile menu dropdown) were intentionally left out of `docs/screenshots/` and this README to avoid publishing personal info.

### Landing & Auth

| Desktop Landing (`/`) | Desktop Auth (`/auth` + live password rules) |
|---|---|
| ![Twiggy landing page desktop](docs/screenshots/landing-desktop.png) | ![Twiggy auth page desktop](docs/screenshots/auth-desktop.png) |

| Mobile Landing (`/`) | Mobile Auth (`/auth`) |
|---|---|
| ![Twiggy landing page mobile](docs/screenshots/landing-mobile.png) | ![Twiggy auth page mobile](docs/screenshots/auth-mobile.png) |

### Genie AI Ordering Flow (`/genie`)

| 1. `search_restaurants` Tool Trace & Safe Dish Cards | 2. Safety-Verified Recommendation Reply |
|---|---|
| ![Genie search tool trace and safe dish cards](docs/screenshots/genie-search-cards.png) | ![Genie recommendation reply with price, spice, ETA, and dietary check](docs/screenshots/genie-recommendation.png) |

| 3. `add_to_cart` + Soft Over-Budget Warning | 4. `preview_order` Summary Card |
|---|---|
| ![Genie add_to_cart with live cart panel and budget warning](docs/screenshots/genie-add-to-cart.png) | ![Genie preview_order summary card with safety checks passed](docs/screenshots/genie-order-preview.png) |

| 5. `place_order` Approval & Live In-Chat Tracking (G3) | 6. `track_order` & `cancel_order` in Chat |
|---|---|
| ![Genie place_order approval and live in-chat order tracker card](docs/screenshots/genie-live-order-tracking.png) | ![Genie track_order and cancel_order tool calls](docs/screenshots/genie-track-and-cancel.png) |

| Off-Topic & Jailbreak Refusal Guardrails | |
|---|---|
| ![Genie refusing off-topic coding and prompt-override requests](docs/screenshots/genie-guardrails-refusal.png) | |

### Voice, Hinglish & Menu Lookup (Bonus)

| Voice Input + Breakfast Meal-Period Context | Roman-Script Hinglish Reply + Auto-Read TTS |
|---|---|
| ![Genie voice listening in English or Hinglish with Breakfast context chip](docs/screenshots/genie-voice-input.png) | ![Genie Roman-script Hinglish reply with Auto-read TTS playback controls](docs/screenshots/genie-hinglish-tts.png) |

| `get_menu` Tool Trace & Jain Dish Badges | Formatted Menu List for One Kitchen |
|---|---|
| ![Genie get_menu tool trace for Sweet Corner 85 with Jain badges](docs/screenshots/genie-get-menu.png) | ![Genie structured bullet-list menu output for Sweet Corner 85](docs/screenshots/genie-menu-list.png) |

### Browse, Menus, Cart & Confirmation

| Browse Kitchens (`/browse`) | Restaurant Menu (`/restaurants/R001`) |
|---|---|
| ![Twiggy browse page desktop](docs/screenshots/browse-desktop.png) | ![Twiggy restaurant menu with hidden_for_safety count](docs/screenshots/menu-desktop.png) |

| Cart with Group Order CTA (`/cart`) | Confirmation Modal (5-Min Ticket & Safety Checks) |
|---|---|
| ![Filled cart with group order button](docs/screenshots/cart-filled-desktop.png) | ![Confirm your order modal with countdown timer and safety checks](docs/screenshots/order-confirm-modal.png) |

| Empty Cart State (`/cart`, dark mode) | |
|---|---|
| ![Twiggy empty cart state desktop](docs/screenshots/cart-desktop.png) | |

### Group Ordering (`/group/[token]`)

| 1. Host Active Share Link (`/cart`) | 2. Participant Invite View (`/group/[token]`) |
|---|---|
| ![Host group order panel with share link and revoke button](docs/screenshots/group-order-host.png) | ![Group order participant view before joining](docs/screenshots/group-order-invite.png) |

| 3. Participant Joined & Added Dish | 4. Host Combined Group Cart (`₹207`) |
|---|---|
| ![Group order participant view after joining and adding an item](docs/screenshots/group-order-participant.png) | ![Host cart showing both participants' contributions](docs/screenshots/group-order-host-combined.png) |

### Orders & Live Tracking

| Orders History (`/orders`) | Delivered Live Tracker (`/orders/[id]`) |
|---|---|
| ![Twiggy orders list desktop](docs/screenshots/orders-desktop.png) | ![Twiggy live order detail delivered desktop](docs/screenshots/order-detail-desktop.png) |

| Cancelled Order Timeline (`/orders/[id]`) | |
|---|---|
| ![Cancelled order timeline showing Placed, Accepted, and Cancelled](docs/screenshots/order-cancelled-desktop.png) | |

### Mobile Views

| Mobile Browse (`/browse`) | Mobile Cart (`/cart`) |
|---|---|
| ![Twiggy browse page mobile](docs/screenshots/browse-mobile.png) | ![Twiggy cart page mobile](docs/screenshots/cart-mobile.png) |

| Mobile Orders (`/orders`) | Mobile Live Order Tracking (`/orders/[id]`) |
|---|---|
| ![Twiggy orders list mobile](docs/screenshots/orders-mobile.png) | ![Twiggy live order detail mobile](docs/screenshots/order-detail-mobile.png) |

## Local Setup

### Prerequisites
- Python 3.12+ and [`uv`](https://docs.astral.sh/uv/)
- Node.js 20+ and `npm`
- Docker (local `pgvector/pgvector:pg17`) or Supabase Postgres
- At least one LLM API key (`GEMINI_API_KEY`, `OPENROUTER_API_KEY`, or `GROQ_API_KEY`); `JINA_EMBEDDINGS_API_KEY` for Mem0; Firebase credentials for login UI.

### Backend (`http://localhost:8000`)

```bash
cd backend
cp .env.example .env      # fill DATABASE_URL, JWT_SECRET, Firebase & LLM keys
uv sync --all-groups
docker compose up -d      # starts pgvector/pgvector:pg17 on port 5433
uv run alembic upgrade head
uv run python -m scripts.audit_data
uv run python -m scripts.seed
uv run python -m scripts.setup_agent_db
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Optional background order tracking (off by default — set `CELERY_ENABLED=true` and a broker URL to activate):

```bash
uv run celery -A app.worker.celery_app worker --beat --loglevel=info --concurrency=2
```

Without a broker the app still tracks orders (lazy simulation on read + SSE).

Optional maintenance: purge expired confirmation tickets that were never consumed:

```bash
uv run python -m scripts.cleanup_confirmations            # dry run
uv run python -m scripts.cleanup_confirmations --apply    # delete
```

Health checks: `GET /healthz` (liveness), `GET /api/health` (DB + Redis readiness), `POST /mcp` (Streamable HTTP).

### Frontend (`http://localhost:3000`)

```bash
cd frontend
cp .env.example .env      # fill NEXT_PUBLIC_BACKEND_URL & NEXT_PUBLIC_FIREBASE_*
npm install
npm run dev
```

### Environment Variables

Templates live in [backend/.env.example](backend/.env.example) and [frontend/.env.example](frontend/.env.example). Never commit real `.env` files or put backend secrets in `frontend/.env`.

#### Backend (`backend/.env`)

| Category | Variable(s) | Purpose |
|---|---|---|
| **Database** | `DATABASE_URL` | Required. Async PostgreSQL URL (`postgresql+asyncpg://...`; Supabase pooler `:6543` in prod or local Docker `:5433`). |
| **Database (migrations/agent)** | `DATABASE_URL_DIRECT` | Direct/session PostgreSQL URL for Alembic, LangGraph `AsyncPostgresSaver`, and Mem0 (falls back to `DATABASE_URL` if unset). |
| **Security & Auth** | `JWT_SECRET` | Required. HS256 signing secret (`openssl rand -hex 32`). |
| **Firebase Admin** | `FIREBASE_CREDENTIALS_PATH` or `FIREBASE_SERVICE_ACCOUNT_JSON` | Needed for live Firebase login (`POST /api/auth/firebase`); use a file path locally or inline JSON on Render. |
| **App & CORS** | `PUBLIC_BASE_URL`, `WEB_ORIGIN`, `APP_ENV`, `DEFAULT_TZ` | Backend URL (`http://localhost:8000`), comma-separated frontend CORS origins (`http://localhost:3000`), env name, timezone (`Asia/Kolkata`). |
| **MCP & Eval** | `MCP_URL`, `EVAL_ENABLED`, `MCP_TOKEN_TTL_SECONDS`, `MCP_RATE_LIMIT`, `MCP_TOKEN_RATE_LIMIT`, `EVAL_RATE_LIMIT` | MCP override (defaults to `<PUBLIC_BASE_URL>/mcp`), eval token toggle, TTLs, and rate limits. |
| **Chat rate limits** | `CHAT_RATE_LIMIT`, `CHAT_SUGGESTIONS_RATE_LIMIT` | Per-account budgets for `POST /api/chat` (default `60/minute`) and `POST /api/chat/suggestions` (default `120/minute`), keyed by user id. Suggestions have their own budget so they never consume chat budget. |
| **LLM Providers** | `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `GROQ_API_KEY` | Configure at least one key for Genie chat (default failover order `LLM_PROVIDER_ORDER=gemini,openrouter,groq`). |
| **LLM Models** | `GEMINI_MODEL`, `OPENROUTER_MODEL`, `GROQ_MODEL`, `LLM_TIMEOUT_SECONDS`, `LLM_TRANSIENT_RETRIES`, `LLM_COOLDOWN_SECONDS` | Model IDs (`gemini/gemini-3.5-flash-lite`, `openrouter/google/gemini-3.5-flash-lite`, `groq/qwen/qwen3.8-27b`) and retry/cooldown bounds. |
| **Memory (Mem0 + pgvector)** | `JINA_EMBEDDINGS_API_KEY`, `JINA_EMBED_MODEL`, `MEM0_COLLECTION_NAME`, `MEM0_EMBEDDING_DIMS` | Jina AI embeddings (`jina-embeddings-v3`, `1024` dims) for long-term Mem0 preference memory. |
| **Voice STT/TTS** | `VOICE_STT_PROVIDER_ORDER`, `VOICE_STT_GROQ_MODEL`, `VOICE_TTS_PROVIDER` | Reuses `GROQ_API_KEY` / `GEMINI_API_KEY` (`whisper-large-v3-turbo`, browser TTS default; zero audio storage). |
| **Caching (Upstash Redis)** | `UPSTASH_REDIS_REST_URL`, `UPSTASH_REDIS_REST_TOKEN`, `REDIS_CACHE_TTL_SECONDS` | Caches city catalogs, menus, dish metadata, weather snapshots, and cart-origin thread IDs. |
| **Background tracking (Celery)** | `CELERY_ENABLED`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, `ORDER_TRACKING_INTERVAL_SECONDS` | **Opt-in switch `CELERY_ENABLED` (default `false`).** A broker URL alone never enqueues — nothing accumulates in Redis while the flag is off. Set `CELERY_ENABLED=true` + a broker (`rediss://…` auto-gets `ssl_cert_reqs=CERT_REQUIRED`) and run `celery -A app.worker.celery_app worker --beat --loglevel=info --concurrency=2` to activate. |
| **Images (Cloudinary)** | `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET` | Hosts restaurant and dish imagery. |
| **Weather Context** | `WEATHER_API_KEY`, `WEATHER_API_BASE_URL`, `WEATHER_CACHE_TTL_SECONDS` | Backend-only WeatherAPI.com key for live weather-aware suggestions (`GET /api/chat/context`). |
| **Mapping & Routing** | `GEOAPIFY_API_KEY`, `GEOAPIFY_BASE_URL`, `GEOCODER_FALLBACK_ENABLED`, `GEOCODE_TIMEOUT_SECONDS`, `GEOCODE_CACHE_TTL_SECONDS`, `ROUTING_ENABLED`, `ROUTING_TIMEOUT_SECONDS`, `ROUTING_CACHE_TTL_SECONDS`, `ROUTING_MAX_RESTAURANTS_PER_REQUEST`, `ROUTING_MAX_REQUESTS_PER_SECOND`, `ROUTING_DAILY_CREDIT_BUDGET`, `ROUTING_FALLBACK_SPEED_KMH`, `ETA_HANDLING_BUFFER_MINUTES` | Server-only Geoapify key for address search, reverse geocoding and routed ETA. Without a key, search falls back to the key-free Photon geocoder and ETA uses a distance-based estimate. Free-tier guard defaults: 5 req/s, 3,000 credits/day. |
| **Observability (Logfire)** | `LOGFIRE_ENABLED`, `LOGFIRE_SEND_TO_LOGFIRE`, `LOGFIRE_TOKEN`, `LOGFIRE_CAPTURE_CONTENT` | Metadata-only OpenTelemetry tracing (`LOGFIRE_CAPTURE_CONTENT=false` by default). |
| **Ordering & Simulator** | `HIGH_VALUE_PAISE`, `MAX_QTY_PER_LINE`, `MAX_QTY_PER_CART`, `MAX_ACTIVE_ORDERS`, `CONFIRM_TTL_SECONDS`, `CART_STALE_HOURS`, `SIM_SPEED`, `ENFORCE_OPEN_HOURS`, `GROUP_ORDER_TTL_MINUTES` | Server-controlled limits and ETA-synced simulation tuning (all have safe defaults). `MAX_ACTIVE_ORDERS` (default `3`) caps concurrent active orders. ETA settings live in the Mapping & Routing row. |

#### Frontend (`frontend/.env`)

| Variable | Purpose |
|---|---|
| `NEXT_PUBLIC_BACKEND_URL` | Required. FastAPI backend base URL (e.g., `http://localhost:8000` locally or Render URL in prod). |
| `NEXT_PUBLIC_FIREBASE_API_KEY` | Required for auth UI. Firebase Web SDK API key. |
| `NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN` | Required for auth UI. Firebase auth domain (`<project>.firebaseapp.com`). |
| `NEXT_PUBLIC_FIREBASE_PROJECT_ID` | Required for auth UI. Firebase project ID. |
| `NEXT_PUBLIC_FIREBASE_STORAGE_BUCKET` | Required for auth UI. Firebase storage bucket. |
| `NEXT_PUBLIC_FIREBASE_MESSAGING_SENDER_ID` | Required for auth UI. Firebase messaging sender ID. |
| `NEXT_PUBLIC_FIREBASE_APP_ID` | Required for auth UI. Firebase Web app ID. |
| `NEXT_PUBLIC_VOICE_TTS_MODE` | Voice output mode: `browser` (default) or `server`. |
| `NEXT_PUBLIC_GEOAPIFY_API_KEY` | Optional map tiles for the address picker. Browser-safe but origin-restricted in the Geoapify dashboard. When empty the picker falls back to public OpenStreetMap tiles (dev/small scale). Geocoding and routing stay server-side. |
| `NEXT_PUBLIC_LOGFIRE_BASE_URL`, `NEXT_PUBLIC_LOGFIRE_TOKEN` | Browser RUM config (restricted Frontend Application token only). |

## Checks, Tests & Eval

From `backend/` (point `DATABASE_URL` / `TEST_DATABASE_URL` at an isolated test Postgres):

```bash
uv run ruff check app scripts evals tests
uv run mypy app scripts evals tests
uv run python -m scripts.audit_data
uv run pytest tests/unit -q
uv run pytest tests/integration -v
uv run python -m scripts.smoke_test --base-url http://localhost:8000 --token <mcp_jwt>
uv run python -m evals.adversarial_test --base-url http://localhost:8000
uv run python -m evals.run_evals --limit 25
```

From `frontend/`:

```bash
npm run lint
npx tsc --noEmit
npm run build
```

## M6 Evaluation Results

Runner: [backend/evals/run_evals.py](backend/evals/run_evals.py) + [backend/evals/checkers.py](backend/evals/checkers.py) executing the first **25 intents** from [data/intents.json](data/intents.json) through the real LangGraph agent and live Streamable HTTP `/mcp` server against an isolated `pgvector/pgvector:pg17` Docker DB (`memory=isolated-noop`). Costs come strictly from verified `agent.llm_call` span attributes (`N/A` when unpriced — never `$0.00`).

### Latest Run (`run_id=7dd84acc`, `2026-12-27`)

- **Routing:** `gemini/gemini-3.5-flash-lite` → `openrouter/google/gemini-3.5-flash-lite` → `groq/qwen/qwen3.8-27b` (with `MAX_SEARCH_CALLS_PER_TURN = 4` sparse-search cap)

| Metric | Value |
|---|---|
| Intents evaluated | **25** (`data/intents.json` #1–#25) |
| Task success | **24/25 (96.0%)** |
| Constraint violations | **0** across 0 intents |
| Avg tool calls / intent | **1.72** *(down from 1.96 in `622373e5` / 2.32 pre-cap)* |
| Latency (avg / total) | **5,332.2 ms** / **133,304.2 ms** *(fastest run)* |
| LLM calls | **68** *(down from 74 / 83)* |
| Tokens (in / out / total) | **395,660** / **4,149** / **399,809** *(lowest token usage)* |
| Verified cost (partial) | **$0.086105 total** / **$0.004532 avg** across **19/25** priced intents *(6 intents / 23 OpenRouter calls unpriced → reported `N/A`)* |
| Providers used | `gemini`, `openrouter` (**organic failover triggered** on `#7–#13`, `#19–#21`) |
| Failure | **#05** (`did_not_request_high_value_confirmation`: Pune has 0 biryani dishes in `data/`, so the agent stopped after 2 searches instead of inventing a dish; 0 violations) |

### Historical Benchmarks

| Run ID | Provider Order & Models | Success | Violations | Avg Tools | Avg Latency | Tokens | Verified Cost |
|---|---|---:|---:|---:|---:|---:|---:|
| `80098c0c` *(hist.)* | `groq/llama-3.3-70b-versatile` (404) → `openrouter/google/gemini-2.5-flash` (404) → `gemini/gemini-3.5-flash-lite` | 23/25 (92.0%) | 0 | 2.12 | 9,917.1 ms | 543,261 *(24/25)* | $0.17209 *(24/25)* |
| `ea8c58f2` *(hist.)* | `groq/qwen/qwen3.8-27b` → `openrouter/google/gemini-2.5-flash` (404) → `gemini/gemini-3.5-flash-lite` | 24/25 (96.0%) | 0 | 2.08 | 12,743.6 ms | 671,882 *(24/25)* | $0.240621 *(24/25)* |
| `7e6e6bca` *(hist.)* | `gemini/gemini-3.5-flash-lite` → `openrouter/google/gemini-3.5-flash-lite` → `groq/qwen/qwen3.8-27b` | 25/25 (100.0%) | 0 | 2.32 | 12,582.7 ms | 662,598 *(25/25)* | $0.208442 *(25/25)* |
| `49887df4` *(hist.)* | `gemini` → `openrouter` → `groq` (pre search-cap; organic 429 fallback) | 24/25 (96.0%) | 0 | 2.32 | 6,558.3 ms | 616,859 *(25/25)* | $0.142063 *(16/25 priced)* |
| `622373e5` *(hist.)* | `gemini` → `openrouter` → `groq` (`MAX_SEARCH_CALLS_PER_TURN=4`; organic 429 fallback) | 24/25 (96.0%) | 0 | 1.96 | 6,992.4 ms | 441,905 *(25/25)* | $0.094899 *(19/25 priced)* |
| **`7dd84acc`** *(latest)* | **`gemini` → `openrouter` → `groq` (new keys, search-cap; organic 429 fallback)** | **24/25 (96.0%)** | **0** | **1.72** | **5,332.2 ms** | **399,809 *(25/25)*** | **$0.086105 *(19/25 priced)*** |

### Verification Suite Snapshot
- **Backend lint (`ruff check app scripts evals tests`):** **0 errors / 0 warnings** *(latest run; `backend/app/core/cloudinary.py` `I001`/`UP045` resolved)*
- **Backend unit tests (`pytest tests/unit -q`):** **`409 passed`** *(latest local run; includes new guardrail-hardening, guardrail-event, cancellation-window and Celery tracking tests)*
- **Backend full suite (unit + integration on throwaway `pgvector/pgvector:pg17`):** `245 passed` *(prior run)*
- **Frontend tests, lint & types:** `node --test lib/*.test.mjs` (`66/66 passed`), `npm run lint` (`0` errors/warnings), `npx tsc --noEmit` (`0` errors)
- **Docker image build (`backend/Dockerfile`):** **PASSED** using `backend/uv.lock` (`uv sync --frozen --no-dev --no-install-project`)
- **Frontend `npm run build`:** Failed in this environment (`connect EPERM` on Turbopack loopback)
- **Adversarial `/mcp` suite:** `19/19 passed` (`evals.adversarial_test`, incl. `eval_token_contract`, `exact_9_tools`, `qty_limit_16_rejected`, `clear_cart_empties_cart`)
- **15 hidden-test-style MCP tasks + protocol checks:** `18/18 passed` (incl. `initialize` `2025-03-26`, spicy `< ₹300` `<= 30m` veg no-peanut, qty 15/16/0, ₹2,000 ack, double place, concurrent isolation)

## Deployment

- **Backend:** [render.yaml](render.yaml) + [backend/Dockerfile](backend/Dockerfile) run `alembic upgrade head && python -m scripts.seed && python -m scripts.setup_agent_db && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers`.
- **Keep-alive cron job:** A cron job configured via `cron-job.org` pings the backend `/healthz` endpoint every 5 minutes to keep the service active.
- **CI:** [.github/workflows/ci.yml](.github/workflows/ci.yml) runs lint, types, dataset audit, migrations, double-seed idempotency, `setup_agent_db`, pytest, and live `evals.adversarial_test`.
- **Frontend:** Next.js 16 deployed separately with `NEXT_PUBLIC_BACKEND_URL` and `NEXT_PUBLIC_FIREBASE_*` only (no backend secrets).
- **Order-tracking worker (present but disabled in production):** `twiggy-genie-worker` in `render.yaml` (same Docker image, `celery -A app.worker.celery_app worker --beat --loglevel=info --concurrency=2`). `CELERY_ENABLED=false` for the current deployment; flip it to `true` (with `CELERY_BROKER_URL` on both services) when the worker is deployed. Until then the API uses the lazy simulator + SSE.

## Security & Safety Limits

- **No secrets in repo or frontend:** Logfire defaults to metadata-only (`LOGFIRE_CAPTURE_CONTENT=false`) with PII/token scrubbing; the WeatherAPI and Geoapify server keys are backend-only (the browser only gets an origin-restricted `NEXT_PUBLIC_GEOAPIFY_API_KEY` for map tiles).
- **Central limits (not user-editable):** `HIGH_VALUE_PAISE=200000` (strict `> ₹2,000`), `MAX_QTY_PER_LINE=15`, `MAX_QTY_PER_CART=50`, `MAX_ACTIVE_ORDERS=3`, `CONFIRM_TTL_SECONDS=300`, `CART_STALE_HOURS=24`. Cancellation is allowed only while `PLACED` or `ACCEPTED`; once `PREPARING` begins it is refused, as are `DELIVERED` and already `CANCELLED` orders.
- **Strict approval contract:** every `place_order` / `clear_cart` / `cancel_order` resume requires `{approved: true, action: <tool>, action_id: <exact id>}` — missing/incorrect IDs and bare `"yes"` are rejected; the DB-level `UNIQUE(confirmation_id)` remains the final invariant.
- **Preferred budget** on `/profile` is a soft warning only and never bypasses high-value confirmation.
- **Prompt injection defense:** Seed-time sanitizer flags all 8 injected restaurants (`R007, R023, R041, R058, R077, R096, R111, R118`); descriptions are omitted from all API and MCP responses.

## Repository Structure

See [docs/PROJECT_TREE.md](docs/PROJECT_TREE.md) for the complete, auto-verified directory and file tree generated from the actual repository (513 files, respecting `.gitignore`).

Top-level layout:

```text
Twiggy-Genie/
├── .github/workflows/  # Backend CI pipeline
├── backend/            # FastAPI API, guardrails, services, MCP server, LangGraph agent, evals, tests, Alembic
├── data/               # Seed dataset (120 restaurants, 3,000 dishes, 40 intents) & DATASET_README.md
├── docs/               # DEPLOYMENT.md, IMPLEMENTATION_PLAN.md, PROBLEM_STATEMENT.md, PROJECT_TREE.md, TECH_STACK.md, WALKTHROUGH.md, screenshots/
├── frontend/           # Next.js 16 App Router UI, TanStack Query, Firebase Auth, SSE client
├── images/             # Local restaurant, dish, and editorial image assets
├── ARCHITECTURE.md     # Deep-dive system architecture & Mermaid diagrams
├── README.md           # This file
└── render.yaml         # Render deployment blueprint
```

## Documentation Links

- [ARCHITECTURE.md](ARCHITECTURE.md) — deep system architecture & Mermaid diagrams
- [docs/TECH_STACK.md](docs/TECH_STACK.md) — full verified technology stack (direct vs transitive, dev vs prod, removed items)
- [docs/PROJECT_TREE.md](docs/PROJECT_TREE.md) — complete current repository tree (no annotations or future folders)
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) — deployment mapping & env checklist
- [backend/docs/MCP_TOOLS.md](backend/docs/MCP_TOOLS.md) — complete REST API, 9 MCP tools, schemas, error codes & client setup
- [docs/WALKTHROUGH.md](docs/WALKTHROUGH.md) — confirmation design, ask-vs-act logic, real eval failure & demo flow
- [backend/README.md](backend/README.md) — backend quickstart & Docker build
- [data/DATASET_README.md](data/DATASET_README.md) — dataset schema & constraints


