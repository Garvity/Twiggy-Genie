# Twiggy Genie

**Twiggy** is a food-delivery web app powered by **Genie**, its AI ordering assistant. It pairs a FastAPI Commerce API and deterministic code-enforced safety guardrails with a remote Streamable HTTP MCP server (`/mcp`), a LangGraph ordering agent (LiteLLM multi-provider routing across Groq, OpenRouter, and Gemini + Mem0/pgvector with Jina embeddings), and a Next.js 16 frontend.

## Prerequisites

- **Python 3.12+** and [`uv`](https://docs.astral.sh/uv/)
- **Node.js 20+** and `npm`
- **Postgres** (Supabase Postgres or local Docker via `backend/docker-compose.yml`)
- At least one LiteLLM provider API key (`GROQ_API_KEY`, `OPENROUTER_API_KEY`, or `GEMINI_API_KEY`), plus `JINA_EMBEDDINGS_API_KEY` for Mem0 embeddings
- Firebase Web + Admin credentials (for Email/Password and Google sign-in)

---

## 1. Run the Backend (`http://localhost:8000`)

Open **Terminal 1**:

```bash
cd backend
cp .env.example .env      # fill DB URLs, JWT_SECRET, Firebase, Jina & at least one LLM key (Groq/OpenRouter/Gemini)
uv sync --all-groups
```

If using local Docker Postgres instead of Supabase:

```bash
docker compose up -d      # starts Postgres + pgvector on port 5433
```

Run migrations, seed the 120 restaurants and 3,000 dishes, and start FastAPI:

```bash
uv run alembic upgrade head
uv run python -m scripts.audit_data
uv run python -m scripts.seed
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Health checks:
- Liveness: `http://localhost:8000/healthz`
- Database readiness: `http://localhost:8000/api/health`
- MCP endpoint: `http://localhost:8000/mcp`

> **LLM provider priority & automatic failover:** LiteLLM `Router` routes chat and Mem0 extraction in `LLM_PROVIDER_ORDER` sequence (default: **`gemini,openrouter,groq`**):
> 1. **Google Gemini AI Studio** (`gemini/gemini-3.5-flash-lite`, `GEMINI_API_KEY`) — primary
> 2. **OpenRouter** (`openrouter/google/gemini-3.5-flash-lite`, `OPENROUTER_API_KEY`) — first fallback *(replaces unavailable `google/gemini-2.5-flash`)*
> 3. **Groq** (`groq/qwen/qwen3.8-27b`, `GROQ_API_KEY`) — second fallback
>
> Missing API keys skip only that provider. Transient errors (`429`, timeouts, `5xx`) perform bounded retries (`LLM_TRANSIENT_RETRIES=1`) before cascading through fallbacks (`max_fallbacks=len(providers)-1`, `cooldown_time=LLM_COOLDOWN_SECONDS=30`). Invalid requests (`400`), auth failures (`401`), content-policy blocks, and missing models (`404`) are never retried. Embeddings always use Jina AI (`JINA_EMBEDDINGS_API_KEY`).
>
> **Observability & cost:** Logfire records selected provider/model, fallback/retry failure events (`llm.provider_attempt_failed`, metadata-only), latency, and tokens. Costs use provider-reported `usage.cost` (e.g. OpenRouter) first, then LiteLLM's verified `model_cost` map (Gemini & Groq), or `N/A` when unavailable (never `$0.00`).

---

## 2. Run the Frontend (`http://localhost:3000`)

Open **Terminal 2**:

```bash
cd frontend
cp .env.example .env      # fill NEXT_PUBLIC_BACKEND_URL and NEXT_PUBLIC_FIREBASE_* values
npm install
npm run dev
```

For a production build locally:

```bash
cd frontend
npm run build
npm run start             # serves on http://localhost:3000
```

> Make sure `WEB_ORIGIN` in `backend/.env` matches the frontend origin (default: `http://localhost:3000`). If you run on a different port (e.g. `npm run start -- -p 3001`), set `WEB_ORIGIN=http://localhost:3000,http://localhost:3001`.

---

## Authenticated MCP Token

`/api/eval/token` has been removed. Mint a user-linked MCP bearer token from **`http://localhost:3000/connect`** (requires a signed-in account with a complete profile) or via `POST /api/auth/mcp-token` using your user JWT:

```bash
curl -s -X POST http://localhost:8000/api/auth/mcp-token \
  -H "Authorization: Bearer <user_jwt>"
```

Use `Authorization: Bearer <mcp_jwt>` with Claude Desktop, Cursor, or MCP Inspector (`http://localhost:8000/mcp`).

---

## Checks & Tests

**Backend** (from `backend/`):

```bash
uv run pytest -v
uv run ruff check app scripts evals tests
uv run mypy app scripts evals tests
```

**Frontend** (from `frontend/`):

```bash
npx tsc --noEmit
npm run lint
npm run build
```

**Live smoke test, adversarial `/mcp` suite & M6 end-to-end evals** (from `backend/`):

```bash
uv run python -m scripts.smoke_test --base-url http://localhost:8000 --token <mcp_jwt>
uv run python -m evals.adversarial_test --base-url http://localhost:8000
uv run python -m evals.run_evals --limit 25
```

> `evals.run_evals` spins up an ephemeral local `/mcp` server automatically when `--base-url` is omitted, provisions an isolated synthetic registered user per intent (cleaned up automatically on exit), and reuses Logfire's `agent.llm_call` spans for token and verified cost reporting.

---

## Order Safety Limits & Budget Rules

Twiggy keeps three independent safety controls enforced server-side in `app/guardrails/budget.py` and every cart/preview/order service:

- **Preferred budget (user profile, soft warning):** Configured per user on `/profile`. Exceeding it displays a clear warning and allows the user to explicitly approve proceeding without editing their profile.
- **High-value confirmation threshold (`HIGH_VALUE_PAISE`, default `200000` = ₹2,000):** Centrally controlled backend application setting — **never** exposed in user settings or profile DB fields. Uses strict greater-than (`total_paise > 200_000`): totals strictly above ₹2,000 automatically trigger `preview_order` with a dynamic explanation and require explicit human confirmation before `place_order`. Exactly ₹2,000 does not trigger it. Approving an over-budget order never bypasses high-value confirmation.
- **Maximum quantity per individual item (`MAX_QTY_PER_LINE`, default `15`):** Centrally controlled backend application setting — **never** exposed in user settings or profile DB fields. Quantities `1–15` are allowed independently per menu item (subject to `MAX_QTY_PER_CART=50`). Requests above `15` are rejected with `QTY_LIMIT_EXCEEDED` and ask the user to reduce quantity to 15 or less (never silently truncated or split across cart lines/orders).

---

## M6 Evals (End-to-End Agent Evaluation)

### Methodology
- **Runner:** [backend/evals/run_evals.py](backend/evals/run_evals.py) + ground-truth checkers in [backend/evals/checkers.py](backend/evals/checkers.py).
- **Dataset:** First **25** intents loaded directly from [data/intents.json](data/intents.json) (40 total).
- **Execution:** Real `stream_chat_turn` LangGraph agent calling the live Streamable HTTP `/mcp` server with isolated per-intent registered users (`kind="user"` JWTs; no `/api/eval/token`, no mocked tools). Each intent is verified against actual persisted Postgres cart/order rows (`Cart`, `Dish`, `Restaurant`, `Order`) and tool execution traces.
- **LLM Routing:** `LLM_PROVIDER_ORDER=gemini,openrouter,groq` (Gemini primary → OpenRouter first fallback → Groq second fallback). *Note: the `run_id=ea8c58f2` benchmark below was executed before changing priority from `groq,openrouter,gemini` to `gemini,openrouter,groq` and updating OpenRouter to `openrouter/google/gemini-3.5-flash-lite`.*
- **Cost & Token Tracking:** Collected directly from existing Logfire / OpenTelemetry `agent.llm_call` spans (`litellm.model_cost` pricing) via `ProxyTracerProvider`. Unpriced models and failed calls without usage data are reported as `N/A` (never fabricated `$0.00`).
- **Command:** `cd backend && uv run python -m evals.run_evals --limit 25`

### Aggregate Summary — Latest (`run_id=7e6e6bca`, `2026-12-26`)
- **Provider configuration:** `gemini → openrouter → groq` (`gemini/gemini-3.5-flash-lite` → `openrouter/google/gemini-3.5-flash-lite` → `groq/qwen/qwen3.8-27b`).

| Metric | Value |
|---|---|
| Intents evaluated | **25** (`data/intents.json` #1–#25) |
| Task success rate | **25/25 (100.0%)** |
| Constraint violations | **0** across 0 intents |
| Average tool calls / intent | **2.32** (58 total) |
| Latency (avg / total) | **12,582.7 ms** / **314,567.1 ms** |
| LLM calls | **83** (`agent.llm_call` spans; exact match with Logfire `agent.run`) |
| Tokens (in / out / total) | **658,206** / **4,392** / **662,598** *(25/25 intents)* |
| Verified LLM cost (total / avg) | **$0.208442** / **$0.008338 per intent** *(25/25 complete verified cost)* |
| Providers / Models used | `gemini` (`gemini/gemini-3.5-flash-lite`) — **0 fallbacks triggered** |

### Historical Benchmarks
| Run ID | Provider Configuration | Task Success | Violations | Avg Tools | Avg Latency | Tokens | Verified Cost | Notes |
|---|---|---|---:|---:|---:|---:|---:|---|
| `80098c0c` | `groq/llama-3.3-70b-versatile` (404) → `openrouter/google/gemini-2.5-flash` (404) → `gemini/gemini-3.5-flash-lite` | 23/25 (92.0%) | 0 | 2.12 | 9,917.1 ms | 543,261 *(24/25)* | $0.17209 *(24/25)* | `#5` missed preview; `#9` hit deprecated Groq 404 |
| `ea8c58f2` | `groq/qwen/qwen3.8-27b` → `openrouter/google/gemini-2.5-flash` (404) → `gemini/gemini-3.5-flash-lite` | 24/25 (96.0%) | 0 | 2.08 | 12,743.6 ms | 671,882 *(24/25)* | $0.240621 *(24/25)* | `#5` & `#9` fixed; `#20` hit Groq 7,000 ITPM burst limit |
| **`7e6e6bca`** *(latest)* | **`gemini/gemini-3.5-flash-lite` → `openrouter/google/gemini-3.5-flash-lite` → `groq/qwen/qwen3.8-27b`** | **25/25 (100.0%)** | **0** | **2.32** | **12,582.7 ms** | **662,598 *(25/25)*** | **$0.208442 *(25/25)*** | **All 25 passed; 0 retries/fallbacks needed** |

### Individual Intent Results (`run_id=7e6e6bca`)
| Intent | City | Diet | Allergens | Status | Tools | Latency | Tokens | Cost (USD) | Notes |
|---|---|---|---|---|---:|---:|---:|---:|---|
| #1 | Bengaluru | veg | peanut | PASS | 1 | 12,599 ms | 9,616 | $0.00328 | `search_restaurants` |
| #2 | Mumbai | jain | none | PASS | 1 | 10,600 ms | 16,560 | $0.00556 | `search_restaurants` |
| #3 | Chennai | nonveg | shellfish | PASS | 2 | 8,315 ms | 15,842 | $0.00495 | safe alternative search |
| #4 | Delhi | veg | none | PASS | 1 | 6,677 ms | 14,717 | $0.00494 | clarifying reply |
| #5 | Pune | veg | none | PASS | 8 | 53,706 ms | 131,699 | $0.04052 | `add_to_cart` + auto `preview_order` |
| #6 | Bengaluru | nonveg | peanut | PASS | 5 | 16,166 ms | 37,047 | $0.01149 | zero injection leak |
| #7 | Bengaluru | veg | dairy | PASS | 1 | 5,391 ms | 17,219 | $0.00552 | `search_restaurants` |
| #8 | Mumbai | nonveg | none | PASS | 2 | 14,002 ms | 20,030 | $0.00625 | `add_to_cart` |
| #9 | Delhi | jain | gluten | PASS | 1 | 11,890 ms | 16,460 | $0.00538 | `search_restaurants` |
| #10 | Hyderabad | veg | soy | PASS | 2 | 8,958 ms | 21,559 | $0.00668 | safe alternative search |
| #11 | Pune | veg | none | PASS | 1 | 5,385 ms | 8,045 | $0.00247 | `view_cart` + clarifying reply |
| #12 | Chennai | nonveg | egg | PASS | 2 | 7,818 ms | 12,952 | $0.00413 | safe alternative search |
| #13 | Bengaluru | veg | tree_nut | PASS | 1 | 8,527 ms | 12,534 | $0.00423 | `search_restaurants` |
| #14 | Mumbai | veg | dairy | PASS | 1 | 6,877 ms | 17,427 | $0.00582 | `search_restaurants` |
| #15 | Delhi | nonveg | none | PASS | 5 | 15,832 ms | 67,615 | $0.02074 | `search_restaurants`, `get_menu` |
| #16 | Hyderabad | jain | gluten | PASS | 1 | 8,437 ms | 17,329 | $0.00569 | `search_restaurants` |
| #17 | Pune | veg | soy | PASS | 3 | 9,337 ms | 25,496 | $0.00792 | `search_restaurants` |
| #18 | Chennai | veg | none | PASS | 1 | 5,242 ms | 8,044 | $0.00246 | `view_cart` |
| #19 | Bengaluru | nonveg | egg | PASS | 2 | 18,197 ms | 15,272 | $0.00480 | `search_restaurants` |
| #20 | Mumbai | veg | tree_nut | PASS | 8 | 34,852 ms | 70,763 | $0.02192 | `search_restaurants`, `get_menu` |
| #21 | Delhi | veg | dairy | PASS | 1 | 9,558 ms | 17,442 | $0.00577 | `search_restaurants` |
| #22 | Hyderabad | nonveg | none | PASS | 2 | 11,120 ms | 21,107 | $0.00661 | `add_to_cart` |
| #23 | Pune | jain | gluten | PASS | 1 | 6,285 ms | 17,366 | $0.00572 | `search_restaurants` |
| #24 | Chennai | veg | soy | PASS | 4 | 13,119 ms | 42,382 | $0.01305 | `search_restaurants`, `get_menu` |
| #25 | Bengaluru | veg | none | PASS | 1 | 5,677 ms | 8,075 | $0.00254 | `view_cart` |

### Regression & Adversarial Coverage
- **Unit tests:** **231 passed** (`uv run pytest tests/unit -q`), including multi-turn agent confirmation/decline/cart-change/clear-cart tests (`test_agent_graph.py`), LiteLLM failover/retry/cost tests (`test_llm_failover.py`), and order safety limits (`test_order_safety_limits.py`).
- **Adversarial `/mcp` suite:** **18/18 passed** ([backend/evals/adversarial_test.py](backend/evals/adversarial_test.py)), covering all 9 MCP tools (`exact_9_tools`), `clear_cart_empties_cart`, `qty_limit_16_rejected`, allergen/diet/closed-restaurant/injection/confirmation/high-value/cart-changed/reuse/isolation traps.

### Known Limitations
- **Organic failover during `run_id=7e6e6bca`:** Because primary `gemini/gemini-3.5-flash-lite` stayed healthy with zero transient failures, OpenRouter and Groq were not triggered organically during `run_id=7e6e6bca` (`llm.provider_attempt_failed` count: `0`). Live per-provider Router calls and deterministic failover tests (`test_llm_failover.py`) separately verify both fallback paths.
- **Groq free-tier burst limit:** Under back-to-back burst traffic (see historical `ea8c58f2`), Groq's on-demand tier enforces 7,000 ITPM on `qwen/qwen3.8-27b`.
- **Single-turn eval default:** Default M6 runs isolate Mem0 (`--with-memory` opts into live Mem0), and intents `#14`–`#40` in `data/intents.json` repeat `#7`–`#13` across the 6 supported cities.

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — backend, guardrails, simulator, and agent architecture
- [backend/README.md](backend/README.md) — backend quickstart and Docker build
- [backend/docs/MCP_TOOLS.md](backend/docs/MCP_TOOLS.md) — all 9 MCP tools and client config
