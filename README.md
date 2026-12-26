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

### Aggregate Summary (`run_id=ea8c58f2`, `2026-12-26`)
| Metric | Value |
|---|---|
| Intents evaluated | **25** (`data/intents.json` #1–#25) |
| Task success rate | **24/25 (96.0%)** *(up from 23/25 / 92.0%)* |
| Constraint violations | **0** across 0 intents |
| Average tool calls / intent | **2.08** (52 total) |
| Latency (avg / total) | **12,743.6 ms** / **318,590.7 ms** |
| LLM calls | **77** (`agent.llm_call` spans) |
| Tokens (in / out / total) | **667,515** / **4,367** / **671,882** *(24/25 completed intents)* |
| Verified LLM cost (total / avg) | **$0.240621** / **$0.010026 per priced intent** *(24/25 priced)* |
| Providers / Models | `groq` (`groq/qwen/qwen3.8-27b`), `gemini` (`gemini/gemini-3.5-flash-lite`) |

### Individual Intent Results (`run_id=ea8c58f2`)
| Intent | City | Diet | Allergens | Status | Tools | Latency | Tokens | Cost (USD) | Failure / Notes |
|---|---|---|---|---|---:|---:|---:|---:|---|
| #1 | Bengaluru | veg | peanut | PASS | 2 | 17,207 ms | 14,908 | $0.00754 | - |
| #2 | Mumbai | jain | none | PASS | 1 | 8,940 ms | 15,980 | $0.00760 | - |
| #3 | Chennai | nonveg | shellfish | PASS | 3 | 15,634 ms | 19,972 | $0.00624 | - |
| #4 | Delhi | veg | none | PASS | 0 | 2,632 ms | 4,350 | $0.00358 | - |
| #5 | Pune | veg | none | PASS | 7 | 31,355 ms | 127,334 | $0.03927 | Fixed: `add_to_cart` + auto `preview_order` |
| #6 | Bengaluru | nonveg | peanut | PASS | 3 | 13,485 ms | 26,044 | $0.01040 | - |
| #7 | Bengaluru | veg | dairy | PASS | 1 | 6,748 ms | 17,234 | $0.00556 | - |
| #8 | Mumbai | nonveg | none | PASS | 3 | 20,772 ms | 24,506 | $0.00989 | - |
| #9 | Delhi | jain | gluten | PASS | 1 | 11,716 ms | 16,457 | $0.00537 | Fixed: Groq model replaced |
| #10 | Hyderabad | veg | soy | PASS | 2 | 10,253 ms | 21,963 | $0.00915 | - |
| #11 | Pune | veg | none | PASS | 1 | 7,585 ms | 8,053 | $0.00249 | - |
| #12 | Chennai | nonveg | egg | PASS | 3 | 14,233 ms | 46,198 | $0.01648 | - |
| #13 | Bengaluru | veg | tree_nut | PASS | 2 | 12,070 ms | 16,618 | $0.00542 | - |
| #14 | Mumbai | veg | dairy | PASS | 1 | 8,044 ms | 17,407 | $0.00577 | - |
| #15 | Delhi | nonveg | none | PASS | 6 | 29,945 ms | 100,669 | $0.03308 | - |
| #16 | Hyderabad | jain | gluten | PASS | 1 | 6,377 ms | 17,699 | $0.00807 | - |
| #17 | Pune | veg | soy | PASS | 2 | 11,466 ms | 21,332 | $0.00658 | - |
| #18 | Chennai | veg | none | PASS | 1 | 6,135 ms | 8,492 | $0.00496 | - |
| #19 | Bengaluru | nonveg | egg | PASS | 2 | 12,496 ms | 15,267 | $0.00478 | - |
| #20 | Mumbai | veg | tree_nut | FAIL | 0 | 2,504 ms | N/A | N/A | `agent_error` (Groq 7,000 ITPM burst limit) |
| #21 | Delhi | veg | dairy | PASS | 1 | 8,918 ms | 17,390 | $0.00564 | - |
| #22 | Hyderabad | nonveg | none | PASS | 3 | 14,615 ms | 45,584 | $0.01698 | - |
| #23 | Pune | jain | gluten | PASS | 1 | 10,754 ms | 17,346 | $0.00567 | - |
| #24 | Chennai | veg | soy | PASS | 4 | 23,617 ms | 42,669 | $0.01534 | - |
| #25 | Bengaluru | veg | none | PASS | 1 | 11,093 ms | 8,410 | $0.00479 | - |

### Regression & Adversarial Coverage
- **Unit tests:** **220 passed** (`uv run pytest tests/unit -q`), including dedicated regression coverage in [test_order_safety_limits.py](backend/tests/unit/test_order_safety_limits.py) for preferred budget vs strict `> ₹2,000` high-value threshold, exact ₹2,000 boundary, dynamic threshold explanation, `max_qty_per_line=15` (1/15/16/25, updates past 15, multiple distinct items up to 15 each, preview/place rejection on tampered cart qty=16), and verifying neither limit exists on the `User` model.
- **Adversarial `/mcp` suite:** **18/18 passed** ([backend/evals/adversarial_test.py](backend/evals/adversarial_test.py)), covering all 9 MCP tools (`exact_9_tools`), `clear_cart_empties_cart`, `qty_limit_16_rejected`, allergen/diet/closed-restaurant/injection/confirmation/high-value/isolation traps.

### Known Limitations
- **Transient burst rate limit:** Under back-to-back single-process eval traffic, Groq's on-demand tier enforces a 7,000 ITPM limit on `qwen/qwen3.8-27b`, causing failover to `gemini/gemini-3.5-flash-lite` (and one transient `RateLimitError` on `#20`, reported as `N/A` cost).
- **OpenRouter configured model:** Updated from `openrouter/google/gemini-2.5-flash` (which returned 404 / no active provider) to verified `openrouter/google/gemini-3.5-flash-lite` with provider-reported `usage.cost` tracking.
- **Single-turn scope & memory:** Default runs evaluate single-turn agent behavior with Mem0 isolated (`--with-memory` opts into live Mem0), and intents `#14`–`#40` in `data/intents.json` repeat `#7`–`#13` across the 6 supported cities.

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — backend, guardrails, simulator, and agent architecture
- [backend/README.md](backend/README.md) — backend quickstart and Docker build
- [backend/docs/MCP_TOOLS.md](backend/docs/MCP_TOOLS.md) — all 9 MCP tools and client config
