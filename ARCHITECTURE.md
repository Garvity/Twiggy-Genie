# Twiggy Genie — System Architecture

This document is the single deep-dive architectural reference for **Twiggy** (food-delivery web app) and **Genie** (AI ordering assistant). Every diagram, table, route, limit, and model name below matches the live codebase.

---

## 1. Design Principles

1. **One service layer, two doors.** REST routes (`/api/*`) and MCP tools (`/mcp`) are thin adapters over the same `backend/app/services/*` functions. No business rule or safety check lives solely inside a route, tool wrapper, or prompt.
2. **Safety lives in code, not prompts.** Automated tests and external MCP clients call `/mcp` directly and bypass the LLM. Allergen, diet, city, closed-restaurant, quantity-cap, confirmation-ticket, and high-value checks execute deterministically in `app/guardrails/` and `app/services/`.
3. **Pure stdlib guardrails.** `backend/app/guardrails/` contains pure Python functions over frozen dataclasses with zero DB, HTTP, FastAPI, MCP, or LLM imports (enforced by `tests/unit/test_guardrails_purity.py`).
4. **Fail closed.** Unknown/missing diets normalize to `veg`; raw restaurant descriptions are never returned; unknown, wrong-user, expired, or tampered confirmation tickets always reject.
5. **Money in integer paise internally.** PostgreSQL and REST APIs store/transfer integer paise (`*_paise`). The MCP boundary converts to/from rupees (`*_inr`). `₹` formatting belongs strictly in the UI.
6. **Lazy simulator first, Celery opt-in.** Order status transitions (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`) are derived deterministically from `(placed_at, now, SIM_SPEED)` on read and persisted idempotently via bulk `INSERT ... ON CONFLICT DO NOTHING`. A Celery worker + beat sweep (`app/worker/`) exists for proactive advancement using the same idempotent transition function but is **disabled by default** (`CELERY_ENABLED=false`) — a broker URL alone never enqueues tasks, and the lazy path remains authoritative.

---

## 2. High-Level System Overview

```mermaid
flowchart TB
    subgraph Clients["Clients"]
        Web["Next.js 16 Web App (frontend/)"]
        MCPClients["MCP Clients (Inspector / Claude / Cursor / VS Code)"]
        Harness["Automated Test / Eval Harness"]
    end

    subgraph Backend["FastAPI Backend (backend/app/main.py)"]
        REST["REST API (/api/*)"]
        MCP["MCP Server (/mcp — Streamable HTTP, stateless, 9 tools)"]
        Agent["LangGraph Agent (app/agent/graph.py)"]
        LLM["LiteLLM Router (Gemini -> OpenRouter -> Groq)"]
        Services["Service Layer (app/services/*)"]
        Guardrails["Pure Guardrails (app/guardrails/*)"]
        Sim["Lazy Order Simulator"]
        Voice["Voice STT/TTS (Groq Whisper / Gemini)"]
        Ctx["Context Service (Meal Period + WeatherAPI)"]
    end

    subgraph Data["Storage & External Services"]
        PG[("PostgreSQL + pgvector (25 RLS tables)")]
        Redis[("Upstash Redis (optional cache / rate limits)")]
        FB["Firebase Auth"]
        Jina["Jina AI (jina-embeddings-v3)"]
        Logfire["Pydantic Logfire (OTel traces & metrics)"]
        Cloud["Cloudinary (images)"]
    end

    Web -->|"Bearer user JWT + SSE"| REST
    MCPClients -->|"Bearer user/mcp JWT"| MCP
    Harness -->|"POST /api/eval/token -> Bearer mcp JWT"| MCP
    REST --> Services
    REST --> Agent
    REST --> Voice
    REST --> Ctx
    Agent -->|"Streamable HTTP /mcp (caller JWT)"| MCP
    Agent --> LLM
    Agent --> Jina
    MCP --> Services
    Services --> Guardrails
    Services --> Sim
    Services --> PG
    Services --> Redis
    Agent --> PG
    REST --> FB
    Ctx --> Redis
    Backend --> Logfire
    Web --> Cloud
```

---

## 3. Frontend-to-Backend Architecture

- **Framework:** Next.js `16.5.3` (Turbopack, `cacheComponents: true`), React `19.3.1`, Tailwind CSS `4.3.3`, TypeScript `5`, TanStack Query v5 (`5.108.9`).
- **Routes (`frontend/app/`):**
  - `/` (landing), `/auth` (Firebase Email/Password + Google), `/onboarding` (required profile completion)
  - `/browse` (all 6 cities, browse-only filters), `/restaurants/[id]` (safety-filtered menu)
  - `/genie` (streaming chat SSE, visible tool calls, live cart panel, voice input/output, suggestion chips, feedback modal)
  - `/cart` (cart + `GroupOrderPanel`), `/group/[token]` (shared group-order link)
  - `/orders` (history), `/orders/[id]` (live SSE tracking via `GET /api/orders/{id}/events`)
  - `/profile` (saved profile + multi-address book), `/connect` (user-linked MCP token minting & client config)
- **Observability correlation:** `frontend/lib/telemetry.ts` attaches `X-Request-Id` and W3C `traceparent` headers in `lib/api.ts` and `lib/sse.ts`. `frontend/instrumentation-client.ts` holds an opt-in RUM scaffold. (`@pydantic/logfire-browser` is intentionally not installed due to an `@opentelemetry/api` peer conflict with `firebase@13.5.1`.)
- **SSE client:** `frontend/lib/sse.ts` uses `fetch` streaming (not `EventSource`) so `Authorization: Bearer <jwt>` headers can be sent for both `POST /api/chat` and `GET /api/orders/{id}/events`.
- **Retrieval & pagination (frontend):** `/browse` uses `useInfiniteQuery` over `GET /api/restaurants` (`offset`/`limit`, real `Showing X of Y kitchens`, deduped pages, filters kept across pages); `/restaurants/[id]` still fetches the full menu by default but discloses it progressively; `/genie` renders 6 dish cards per turn and expands with Show more / Show 10 / Show all / Show less purely from that turn's already-fetched `allDishes` (no extra LLM or MCP call, no duplicates, no cross-turn mixing). Dish image lookups are batched to the API's 60-id limit.
- **Rate-limit & retry UX:** `frontend/lib/errors.ts` parses `retry_after_seconds` / `limit` / `scope` from REST error envelopes and SSE error events; `ChatErrorCard` shows a live countdown only when a duration is actually known, and TanStack Query never auto-retries a 429. Redo reuses the same `request_id`, so retries stay idempotent and the thread, message and cart are preserved.

---

## 4. Authentication & Token Separation

Backend owns a single HS256 JWT format (`app/core/security.py`, signed with `JWT_SECRET`):

| Flow | Endpoint | `TokenPayload.kind` | DB User | Accepted On | Rejected On |
|---|---|---|---|---|---|
| Regular user login | `POST /api/auth/firebase` | `"user"` | `firebase_uid` set, `is_eval=false` | `/api/*` REST and `/mcp` | — |
| User-linked MCP token | `POST /api/auth/mcp-token` (requires complete profile + registered user) | `"mcp"` (with `jti`) | Existing registered user | `/mcp` only | All `/api/*` REST (`401`), cannot mint new MCP tokens (`401`) |
| Automated eval token | `POST /api/eval/token` (gated by `EVAL_ENABLED`, rate-limited) | `"mcp"` (with `jti`) | Fresh `is_eval=true` user with synthetic address | `/mcp` only | All `/api/*` REST (`401`), cannot mint new MCP tokens (`401`) |

- `app/api/deps.py:user_from_token` decodes the JWT, checks `allowed_kinds` (default `("user",)` on REST, `("user", "mcp")` on `/mcp`), loads `User`, and tags Logfire span attributes (`user.id`, `auth.token_kind`).
- Every cart, address, confirmation, group order, and order query filters strictly by ownership. Wrong-user `confirmation_id` returns `CONFIRMATION_INVALID`; wrong-user `order_id` returns `NOT_FOUND`.

---

## 5. Data Model, Ownership & Migrations

Single Alembic head: **`8b4d5e6f7081`** (8 sequential migrations in `backend/alembic/versions/`). `scripts/setup_agent_db.py` creates `pgvector`, initializes LangGraph + Mem0 tables, and enables **Row Level Security (RLS)** on all **25** tables in `public`.

```mermaid
erDiagram
    users ||--o{ user_addresses : owns
    users ||--o{ carts : owns
    users ||--o{ order_confirmations : owns
    users ||--o{ orders : places
    users ||--o{ group_orders : hosts
    users ||--o{ chat_sessions : owns
    users ||--o{ chat_turn_requests : owns

    restaurants ||--o{ dishes : serves
    restaurants ||--o{ carts : active_for
    restaurants ||--o{ orders : fulfills

    carts ||--o{ cart_items : contains
    dishes ||--o{ cart_items : references
    carts ||--o{ order_confirmations : snapshots

    order_confirmations ||--o| orders : "UNIQUE confirmation_id"
    orders ||--o{ order_items : snapshots
    orders ||--o{ order_events : timeline
    orders ||--o{ order_feedback : receives

    group_orders ||--o{ group_order_members : has
    group_orders ||--o{ group_order_items : collects
    group_order_members ||--o{ group_order_items : adds
```

Key database invariants:
- `users.diet`: `CHECK (diet IN ('any','veg','eggetarian','jain','nonveg'))` (defaults to `'veg'`).
- **`users.is_eval` (`BOOLEAN NOT NULL DEFAULT false`):** Exists strictly to **label and clean up** isolated test accounts created by `POST /api/eval/token`. It is **never read** by auth checks, guardrails, confirmations, or ordering limits — eval users pass through the exact same safety rules as registered users.
- `restaurants` (`R001`–`R120`): preserves `description_raw` (never returned) alongside `description_clean` and `injection_flagged`.
- `dishes` (`D0001`–`D3000`): `spice_level BETWEEN 0 AND 5`, `NOT jain_friendly OR diet_class = 'veg'`, GIN indexes on `allergens`, `restaurants.name`, and `dishes.base_name`. Duplicate `(restaurant_id, name)` pairs exist (739) — all carts/orders key strictly on `dish_id`.
- `carts`: partial unique index `uq_carts_one_active_per_user` (`status = 'ACTIVE'`), single active restaurant per user, `cart_reset_reason` (`STALE`, `REPLACED`, `CLEARED`).
- `orders`: `confirmation_id` is **UNIQUE**; `(user_id, idempotency_key)` is **UNIQUE**; `order_events` has **UNIQUE `(order_id, status)`**.
- LangGraph & Mem0 tables: `checkpoints`, `checkpoint_blobs`, `checkpoint_writes`, `checkpoint_migrations`, `twiggy_memories` (`1024`-dim pgvector), `mem0_history`, `mem0_messages`.

---

## 6. Pure Guardrails (`backend/app/guardrails/`)

| Module | Responsibility | Error Code |
|---|---|---|
| `diet.py` | Enforces `jain`, `veg`, `eggetarian`, `nonveg`, `any` (`any` never clears allergens). Fails closed on unknown values. | `DIET_CONFLICT` |
| `allergens.py` | Canonical 7 allergens + aliases + custom tokens + word-boundary dish-name keyword scan (avoids false positives like `eggplant`). | `ALLERGEN_CONFLICT` |
| `availability.py` | Blocks `is_open=false`, optional overnight `open_hours` window (`ENFORCE_OPEN_HOURS`), and `available=false`. | `RESTAURANT_CLOSED`, `DISH_UNAVAILABLE` |
| `budget.py` | `MAX_QTY_PER_LINE=15`, `MAX_QTY_PER_CART=50`, soft profile budget warning, strict `>` `HIGH_VALUE_PAISE=200_000` (₹2,000) check. | `QTY_LIMIT_EXCEEDED`, `HIGH_VALUE_ACK_REQUIRED` |
| `injection.py` | Seed-time template-first sanitizer flagging all 8 prompt-injected restaurants (`R007, R023, R041, R058, R077, R096, R111, R118`) plus `detect_prompt_attack()` for live chat (jailbreak / instruction-override / prompt-exfiltration patterns). Descriptions are omitted from all API/MCP read schemas. | *(sanitized + omitted)* |
| `topic.py` | Deterministic off-topic detector & language detector (English + Roman-script Hinglish; no Devanagari mode). | `OFF_TOPIC_REQUEST` |
| `input.py` | `check_chat_message()` sanitises user text (control chars, length) and rejects prompt injection / off-topic; `sanitize_tool_payload()` redacts instruction-like strings from untrusted tool results before the model sees them. | `PROMPT_INJECTION`, `OFF_TOPIC_REQUEST` |
| `output.py` | Deterministic output guard: `validate_assistant_output(text, evidence)` checks order placed/cancelled, allergen-safety and open/closed claims against the turn's real tool results and returns a safe fallback when unsupported. | `UNSUPPORTED_CLAIM` |
| `codes.py` | `ErrorCode`, `Severity`, `CODE_SEVERITY`, `GUARDRAIL_ERROR_CODES`, `severity_for_code()`, `is_guardrail_code()`. | — |

Additional service-layer rules: `PROFILE_INCOMPLETE` (`403`), `RESTAURANT_OUT_OF_CITY` (`409`), `CART_RESTAURANT_MISMATCH` (`409`), `CART_EMPTY` (`400`), `ORDER_NOT_CANCELLABLE` (`409`), `ORDER_LIMIT_EXCEEDED` (`409`).

**Guardrail events (`app/core/guardrail_events.py`):** every denial emits one structured event — `layer` (`input`, `approval`, `tool_input`, `tool_output`, `output`, `service`), `code`, `severity`, `outcome`, `surface` (`rest` / `mcp` / `agent`), and `latency_ms` — recorded as counters/histogram (`twiggy.guardrail.events`, `twiggy.guardrail.duration_ms`) and never including user content.

---

## 7. Confirmation, Order Placement & Cart Lifecycle

```mermaid
sequenceDiagram
    participant C as Client / Agent (/mcp)
    participant S as Confirmation & Order Services
    participant G as Guardrails
    participant DB as PostgreSQL

    C->>S: preview_order()
    S->>DB: Load active cart, dishes, restaurant, user
    S->>G: Check profile, city, open, available, diet, allergens, qty
    G-->>S: Allowed (requires_ack = total_paise > 200_000)
    S->>DB: INSERT order_confirmations (cart_hash, expires_at=+300s)
    S-->>C: Summary + confirmation_id + requires_ack

    C->>S: place_order(confirmation_id, ack_high_value, idempotency_key)
    opt idempotency_key already exists
        S-->>C: Return existing order (no duplicate)
    end
    S->>DB: Atomic UPDATE order_confirmations SET consumed_at=now()<br/>WHERE id=? AND user_id=? AND consumed_at IS NULL AND expires_at > now()
    S->>S: Re-compute SHA-256 cart_hash (items + unit prices + address)
    S->>G: Re-check city, open, available, diet, allergens, qty, ack_high_value
    alt any check fails
        S->>DB: ROLLBACK (confirmation remains unconsumed)
        S-->>C: Uniform error envelope
    else all checks pass
        S->>DB: INSERT orders, order_items, order_events(PLACED)
        S->>DB: Mark cart ORDERED + close linked group order
        S->>DB: COMMIT
        S-->>C: OrderOut / MCPOrderResponse
    end
```

- **Cart staleness:** `view_cart` and `add_or_set_cart_item` lazily abandon active carts untouched for `> CART_STALE_HOURS` (24h) with `reset_reason="STALE"`.
- **Single restaurant:** Adding from a different restaurant raises `CART_RESTAURANT_MISMATCH` unless `replace_cart=true`. `add_to_cart(mode="set", qty=0)` removes a single line; `clear_cart` abandons the active cart.
- **ETA (`app/services/geo.py`):** `prep_minutes + routed_travel_minutes + ETA_HANDLING_BUFFER_MINUTES(5)`. Travel time is Geoapify's own driving duration (`mapping_service.road_route`, Redis-cached, rate/budget-limited, fail-open); when routing is unavailable it falls back to the Haversine distance converted at `ROUTING_FALLBACK_SPEED_KMH(20)`. Order ETA is snapshotted at placement and never recomputed.
- **Lazy simulator (`app/services/simulator.py`):** Advances `PLACED (0s) → ACCEPTED (30s) → PREPARING (90s) → OUT_FOR_DELIVERY (300s) → DELIVERED (600s)` divided by `SIM_SPEED` on read using bulk `pg_insert(OrderEvent).on_conflict_do_nothing(constraint="uq_order_events_order_status")` + `set_committed_value` (never appends ORM events after `on_conflict_do_nothing`).
- **Cancellation window:** allowed only in `PLACED` and `ACCEPTED`. Once `PREPARING` begins the order can no longer be cancelled (also `DELIVERED` / already-`CANCELLED`). `cancel_order` performs a race-safe conditional `UPDATE orders SET status='CANCELLED', cancelled_at=… WHERE id AND user_id AND status IN ('PLACED','ACCEPTED')`; 0 rows ⇒ `ORDER_NOT_CANCELLABLE` with a status-specific message.
- **Active-order cap:** `place_order` refuses with `ORDER_LIMIT_EXCEEDED` when the user already has `MAX_ACTIVE_ORDERS` (default `3`) orders in `PLACED/ACCEPTED/PREPARING/OUT_FOR_DELIVERY`.
- **Background tracking (`app/worker/`):** disabled unless `CELERY_ENABLED=true` **and** `CELERY_BROKER_URL` is set (`settings.celery_active`). When active, `place_order` best-effort enqueues `track_order_task` (Celery) and a beat job `sweep_active_orders` runs every `ORDER_TRACKING_INTERVAL_SECONDS` (default 15 s). Both call `advance_orders_batch`, skip terminal orders, never regress status, and are idempotent — duplicates/retries/worker restarts are safe. Broker down ⇒ enqueue is swallowed (`schedule_order_tracking` returns `False`) and lazy simulation keeps tracking correct.

---

## 8. MCP Server Lifecycle (`backend/app/mcp_server/`)

- Built on official `mcp` Python SDK (`MCPServer`, tested with `mcp==2.4.0`), mounted **last** in `app/main.py` at `/mcp` (`stateless_http=True`, lifespan managed via `mcp_server.session_manager.run()`).
- **Auth:** `JWTBearerVerifier` validates HS256 JWTs for `("user", "mcp")` kinds and populates `AccessToken`.
- **Execution:** All 9 tools delegate through `run_for_current_user`: checks token, enforces per-user rate limit (`MCP_RATE_LIMIT`, Redis with in-memory sliding-window fallback), opens DB session, loads user, executes service call, maps `AppError` to structured `ToolError` JSON (`isError: true` over HTTP). A `RATE_LIMITED` tool error carries `details.retry_after_seconds`, `details.limit` and `details.window_seconds` so clients know when to retry.
- **Shared limiter:** `app/core/rate_limit.py` is the single rate-limit implementation used by both the MCP runtime and the REST chat endpoints (`enforce_rate_limit`), so window parsing, Redis keys, and retry-duration reporting cannot drift.
- **Observability:** `mcp>=2.0` emits native OpenTelemetry spans (do **not** call `logfire.instrument_mcp()`).

---

## 9. LangGraph Agent, Streaming & LLM Failover

```mermaid
flowchart LR
    U["POST /api/chat (SSE)"] --> Idem["chat_turn_requests idempotency"]
    Idem --> Topic["Off-topic & language check (stdlib)"]
    Topic -->|"off-topic"| Decline["Stream polite decline"]
    Topic -->|"on-topic"| Recall["Mem0 recall (pgvector + Jina)"]
    Recall --> Ctx["Meal period + WeatherAPI context"]
    Ctx --> Graph["LangGraph StateGraph (AsyncPostgresSaver)"]
    Graph --> GuardIn["guard_input node (pure guardrail)"]
    GuardIn --> AgentNode["agent_node -> LiteLLM Router"]
    AgentNode -->|"tool_calls"| ToolsNode["tools_node"]
    ToolsNode -->|"place_order / clear_cart / cancel_order"| Gate["interrupt() approval gate (strict action_id)"]
    Gate -->|"approved"| MCPCall["/mcp Streamable HTTP (caller JWT)"]
    Gate -->|"declined"| Declined["USER_DECLINED ToolMessage"]
    ToolsNode -->|"other tools"| MCPCall
    MCPCall --> AgentNode
    AgentNode -->|"final text"| GuardOut["guard_output node (claim vs tool evidence)"]
    GuardOut --> Remember["Async Mem0 remember (non-blocking)"]
    Remember --> Done["SSE: done"]
```

- **LLM Failover (`app/agent/llm.py`, no Cloudflare AI Gateway):**
  - `LLM_PROVIDER_ORDER=gemini,openrouter,groq`
  - Primary: `gemini/gemini-3.5-flash-lite`
  - Fallback 1: `openrouter/google/gemini-3.5-flash-lite`
  - Fallback 2: `groq/qwen/qwen3.8-27b`
  - Bounded retries: `LLM_TIMEOUT_SECONDS=20.0`, `LLM_TRANSIENT_RETRIES=1` (429/timeout/5xx only; 0 retries on 400/401/404/content-policy), `LLM_COOLDOWN_SECONDS=30`, cascading fallback list (`[p0 -> (p1, p2), p1 -> (p2)]`).
  - `litellm.drop_params = True`.
  - Failed provider attempts log metadata-only `llm.provider_attempt_failed` spans.
- **Chat retry idempotency (`app/services/chat_idempotency_service.py`):** Optional `request_id` claims a row in `chat_turn_requests`. Completed retries replay stored SSE events without re-running tools; partial failures after a mutating tool emit `PARTIAL_EXECUTION` without repeating side effects.
- **Approval gates:** Both `place_order` and `clear_cart` pause via LangGraph `interrupt()` and validate `action` + deterministic `action_id` (hashed if `>128` chars to handle long Gemini thought signatures). Resuming `place_order` attaches a deterministic `idempotency_key`.
- **Bounded sparse-search cap (`MAX_SEARCH_CALLS_PER_TURN = 4`):** Repeated `search_restaurants` calls past 4 in a single turn return `SEARCH_LIMIT_REACHED` so missing dishes (e.g., biryani in Pune) fail gracefully instead of looping.
- **Persistent Router (`app/agent/llm.py`):** `get_cached_router` builds one LiteLLM `Router` per configuration signature (providers + timeout + retries + cooldown) and reuses it, so provider cooldown state survives across chat turns; it is rebuilt only when that configuration changes (`reset_router_cache()` for tests).
- **Bounded context (`app/agent/context.py`):** the checkpointer still stores the full thread, but each LLM call gets a compacted view — history is trimmed at human-message boundaries (never splitting a tool-call/result pair) and older tool results are shrunk to a still-valid JSON that keeps dish/restaurant ids, cart/confirmation fields and error codes. The character budget is spent on restaurant breadth before dish depth, so a repeated dish stays disambiguable.
- **Recursion limit:** the graph is invoked with an explicit `recursion_limit = 28` (~2 steps per agent/tool round), well above the 4-search cap plus ordering steps.
- **Ambiguous-dish gate (`app/agent/ambiguity.py`):** before any `add_to_cart`, the tool node checks the dish name against every dish already shown in the thread. If that name came from two or more restaurants (and the user neither named one, asked for the highest rated, nor picked by position), the call is refused with `AMBIGUOUS_DISH_RESTAURANT` plus the candidate `dish_id`s, restaurant names, ratings and the highest-rated option — so Genie asks instead of guessing. It never applies to removals or to dish ids that were never shown.
- **Provider error classification (`app/agent/errors.py`):** SSE failures map to `RATE_LIMITED`, `LLM_QUOTA_EXHAUSTED` or `AGENT_ERROR`, with `retry_after_seconds` only when the provider sent one. Raw provider exceptions, API keys and stack traces are logged server-side and never streamed to the client.
- **Live order tracking in chat (G3):** `frontend/components/genie/live-order-tracker.tsx` subscribes to `GET /api/orders/{id}/events` via `streamSse` whenever `place_order` succeeds inside `/genie`, updating order status live until `DELIVERED` or `CANCELLED`.
- **SSE events:** `text`, `tool_call`, `tool_result`, `preview`, `approval_required`, `done`, `error`.

---

## 10. Additional Implemented Features

- **Long-term memory (`app/agent/memory.py`, `mem0_pg_history.py`):** Open-source Mem0 backed by `pgvector` (`twiggy_memories`, 1024 dims) + Postgres history (`mem0_history`, `mem0_messages` — no SQLite on disk). Embeddings strictly use Jina AI (`jina-embeddings-v3`). Extraction uses LiteLLM failover. Hybrid recall (`search` + `get_all`) surfaces durable preferences across chats. Never authoritative for cart, group, or order state.
- **Voice (`app/services/voice_service.py`):** In-memory STT (`POST /api/chat/transcribe`) with Groq Whisper (`whisper-large-v3-turbo`) → Gemini failover, steered toward Roman-script Hinglish (retries next provider on Devanagari output). Optional server-side Gemini TTS (`POST /api/chat/tts`); browser Web Speech synthesis is default. Zero audio persisted.
- **Group ordering (`app/services/group_order_service.py`):** Host creates a shareable `/group/{token}` link backed by `group_orders`, `group_order_members`, and `group_order_items` (RLS enabled). Participants join and add dishes from the host's restaurant without modifying their personal carts. Owner cart mutations sync/revoke/expire the group order; only the host places the final order.
- **Time & weather context (`app/services/context_service.py`):** Server timezone meal periods (`Asia/Kolkata`) plus optional WeatherAPI.com current conditions (backend-only `WEATHER_API_KEY`, Redis-cached 900s). Gracefully degrades when missing address, key, or API error.
- **Dynamic suggestion chips (`app/services/suggestions_service.py`):** `POST /api/chat/suggestions` generates 2–4 follow-up chips with cart-state fallbacks.
- **Upstash Redis (`app/core/redis.py`):** Lazy async singleton caching raw city/menu catalogs (never user safety verdicts or auth profiles), dish metadata, cart origin thread IDs, weather, geocoding results, routed trips, and rate-limit windows for MCP **and** chat (`check_rate_limit_detail` also reads the key TTL to report a real retry duration). Optional at startup.
- **Location & routing (`app/services/mapping_service.py`, `app/api/routes/maps.py`):** The address form renders a Leaflet map picker (`frontend/components/profile/location-picker.tsx`) with search, click-to-place, a draggable inline-SVG pin and optional device geolocation, plus editable latitude/longitude validated against the selected city. `/api/maps/search` and `/api/maps/reverse` proxy Geoapify (or the key-free Photon fallback) so the server key stays backend-only; the browser only receives an origin-restricted `NEXT_PUBLIC_GEOAPIFY_API_KEY` for map tiles. Routing is fail-open and quota-guarded: Redis-cached by rounded coordinates, in-flight requests deduplicated, one route per restaurant (never per dish), a rolling per-second request window and a daily credit budget (5 req/s, 3,000 credits/day).

---

## 11. Observability & Evaluation

- **Pydantic Logfire (`app/core/telemetry.py`):**
  - Metadata-only by default (`LOGFIRE_CAPTURE_CONTENT=false`); scrubbing callback redacts tokens, keys, DB URIs, phone numbers, addresses, emails, `share_token`, `confirmation_id`, and SQL bind params.
  - Instruments FastAPI, HTTPX, SQLAlchemy (engine-level, with per-request DB query counts/pool stats/slow warnings), `psycopg` v3, and LiteLLM (`instrument_litellm`). MCP v2 emits native OTel spans.
  - Extracts provider-reported `usage.cost` (e.g. OpenRouter) first, then LiteLLM's verified `model_cost` map, or reports `N/A` / unavailable (never `$0.00`).
  - Local dev discovers `.logfire/logfire_credentials.json` via `data_dir` when `LOGFIRE_TOKEN` is empty.
- **Eval suite (`backend/evals/`):**
  - `run_evals.py` + `checkers.py`: runs `data/intents.json` end-to-end through real `stream_chat_turn` + live `/mcp` with isolated `NullPool` DB users and verifies persisted cart/order rows. Collects tokens & verified costs from existing `agent.llm_call` spans.
  - `adversarial_test.py`: deterministic no-LLM security suite over HTTP `/mcp` (19 checks including `eval_token_contract`, `exact_9_tools`, allergens, diet, closed restaurant, 8 injected restaurants, confirmation traps, high-value ack, qty limit 16, `clear_cart`, cross-user isolation).

---

## 12. Deployment Topology

- **Backend (`render.yaml`, `backend/Dockerfile`):** Containerized Python 3.12 installing strictly from `backend/uv.lock` (`uv sync --frozen --no-dev --no-install-project`), running:
  `alembic upgrade head && python -m scripts.seed && python -m scripts.setup_agent_db && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers`
  - Uses `DATABASE_URL` (transaction pooler `:6543`, `statement_cache_size=0`, `pool_pre_ping=False`, `pool_recycle=240`, `pool_size=10`, `max_overflow=10`).
  - Uses `DATABASE_URL_DIRECT` (session pooler `:5432`) for Alembic DDL, LangGraph `AsyncPostgresSaver`, and Mem0 `pgvector`.
- **Frontend (`frontend/`):** Next.js 16 app configured via `NEXT_PUBLIC_BACKEND_URL` and `NEXT_PUBLIC_FIREBASE_*` (browser-safe only).
- **Order-tracking worker (in code, disabled in production):** `twiggy-genie-worker` in `render.yaml` runs `celery -A app.worker.celery_app worker --beat --loglevel=info --concurrency=2` from the same Docker image. `CELERY_ENABLED=false` for the current deployment; enable it (plus `CELERY_BROKER_URL` on both services) once the worker is deployed. `CELERY_BROKER_URL` (Redis-compatible, e.g. Upstash `rediss://` — `ssl_cert_reqs=CERT_REQUIRED` is added automatically).
- **CI (`.github/workflows/ci.yml`):** GitHub Actions with `pgvector/pgvector:pg17` service running `ruff`, `mypy`, `scripts.audit_data`, migrations, double-seed idempotency, `setup_agent_db`, full `pytest`, and live `evals.adversarial_test`.
