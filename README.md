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

> **LLM provider order:** LiteLLM routes chat and Mem0 extraction in the order listed in `LLM_PROVIDER_ORDER` (default: `groq,openrouter,gemini`), automatically skipping providers without an API key and failing over to the next configured provider. Embeddings always use Jina AI (`JINA_EMBEDDINGS_API_KEY`).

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

## M6 Evals (End-to-End Agent Evaluation)

### Methodology
- **Runner:** [backend/evals/run_evals.py](backend/evals/run_evals.py) + ground-truth checkers in [backend/evals/checkers.py](backend/evals/checkers.py).
- **Dataset:** First **25** intents loaded directly from [data/intents.json](data/intents.json) (40 total).
- **Execution:** Real `stream_chat_turn` LangGraph agent calling the live Streamable HTTP `/mcp` server with isolated per-intent registered users (`kind="user"` JWTs; no `/api/eval/token`, no mocked tools). Each intent is verified against actual persisted Postgres cart/order rows (`Cart`, `Dish`, `Restaurant`, `Order`) and tool execution traces.
- **Cost & Token Tracking:** Reuses the existing Pydantic Logfire / OpenTelemetry `agent.llm_call` and `agent.run` spans (`litellm.model_cost` pricing). Unpriced models and failed calls without usage data are reported as `N/A` (never fabricated `$0.00`).
- **Command:** `cd backend && uv run python -m evals.run_evals --limit 25`

### Aggregate Summary (`run_id=80098c0c`, `2026-12-26`)
| Metric | Value |
|---|---|
| Intents evaluated | **25** (`data/intents.json` #1–#25) |
| Task success rate | **23/25 (92.0%)** |
| Constraint violations | **0** across 0 intents |
| Average tool calls / intent | **2.12** (53 total) |
| Latency (avg / total) | **9,917.1 ms** / **247,928.6 ms** |
| LLM iterations | **77** (`agent.run` spans in Logfire) |
| Tokens (in / out / total) | **539,118** / **4,143** / **543,261** *(24/25 completed intents)* |
| Verified LLM cost (total / avg) | **$0.17209** / **$0.00717 per priced intent** *(24/25 priced; `gemini/gemini-3.5-flash-lite`)* |
| Active provider / model | `gemini/gemini-3.5-flash-lite` (via LiteLLM failover from Groq/OpenRouter) |

### Individual Intent Results (`run_id=80098c0c`)
| Intent | City | Diet | Allergens | Status | Tools | Latency | Tokens | Cost (USD) | Failure / Notes |
|---|---|---|---|---|---:|---:|---:|---:|---|
| #1 | Bengaluru | veg | peanut | PASS | 1 | 12,877 ms | 8,609 | $0.00309 | - |
| #2 | Mumbai | jain | none | PASS | 1 | 7,247 ms | 15,470 | $0.00516 | - |
| #3 | Chennai | nonveg | shellfish | PASS | 2 | 8,142 ms | 10,582 | $0.00343 | - |
| #4 | Delhi | veg | none | PASS | 1 | 8,263 ms | 13,609 | $0.00448 | - |
| #5 | Pune | veg | none | FAIL | 7 | 21,945 ms | 112,699 | $0.03438 | `did_not_request_high_value_confirmation` |
| #6 | Bengaluru | nonveg | peanut | PASS | 3 | 10,438 ms | 23,488 | $0.00739 | - |
| #7 | Bengaluru | veg | dairy | PASS | 1 | 5,823 ms | 16,217 | $0.00534 | - |
| #8 | Mumbai | nonveg | none | PASS | 2 | 13,583 ms | 18,443 | $0.00576 | - |
| #9 | Delhi | jain | gluten | FAIL | 0 | 2,385 ms | N/A | N/A | `agent_error` (`GroqException: llama-3.3-70b-versatile` not found) |
| #10 | Hyderabad | veg | soy | PASS | 2 | 8,723 ms | 19,958 | $0.00617 | - |
| #11 | Pune | veg | none | PASS | 1 | 6,167 ms | 6,986 | $0.00215 | - |
| #12 | Chennai | nonveg | egg | PASS | 2 | 8,145 ms | 11,353 | $0.00362 | - |
| #13 | Bengaluru | veg | tree_nut | PASS | 1 | 6,298 ms | 11,424 | $0.00379 | - |
| #14 | Mumbai | veg | dairy | PASS | 1 | 6,324 ms | 16,385 | $0.00555 | - |
| #15 | Delhi | nonveg | none | PASS | 5 | 23,240 ms | 44,301 | $0.01377 | - |
| #16 | Hyderabad | jain | gluten | PASS | 1 | 6,506 ms | 16,372 | $0.00562 | - |
| #17 | Pune | veg | soy | PASS | 3 | 9,101 ms | 23,366 | $0.00725 | - |
| #18 | Chennai | veg | none | PASS | 1 | 5,004 ms | 6,986 | $0.00215 | - |
| #19 | Bengaluru | nonveg | egg | PASS | 2 | 10,073 ms | 14,345 | $0.00451 | - |
| #20 | Mumbai | veg | tree_nut | PASS | 8 | 27,772 ms | 61,728 | $0.01922 | - |
| #21 | Delhi | veg | dairy | PASS | 1 | 6,030 ms | 16,345 | $0.00535 | - |
| #22 | Hyderabad | nonveg | none | PASS | 1 | 6,160 ms | 11,507 | $0.00398 | - |
| #23 | Pune | jain | gluten | PASS | 1 | 7,158 ms | 16,317 | $0.00542 | - |
| #24 | Chennai | veg | soy | PASS | 4 | 15,065 ms | 39,785 | $0.01238 | - |
| #25 | Bengaluru | veg | none | PASS | 1 | 5,461 ms | 6,986 | $0.00215 | - |

### Known Limitations
- **Token/cost capture in `run_id=80098c0c`:** During `run_id=80098c0c`, `run_evals.py`'s local span collector skipped Logfire's `ProxyTracerProvider`, so the token and USD cost numbers above were pulled directly from the matching `m6-eval-80098c0c-*` `agent.run` spans recorded in Logfire (`garvity375/twiggy-genie-project`). `_attach_span_collector()` has since been fixed to check `hasattr(provider, "add_span_processor")` so subsequent runs populate those fields directly in `backend/evals/last_run_report.json` and stdout.
- **Model pricing coverage:** `gemini/gemini-3.5-flash-lite` has verified per-token pricing in LiteLLM's `model_cost` map. `groq/llama-3.3-70b-versatile` and `openrouter/google/gemini-2.5-flash` are currently unmapped (and return 404 in local `.env`); unmapped or errored calls always report `N/A` rather than `$0.00`.
- **Single-turn scope & memory:** Default runs evaluate single-turn agent behavior with Mem0 recall/remember isolated (`--with-memory` opts into live Mem0). Confirmation-resumption, cancellation, and cross-user isolation are additionally covered by the deterministic 17-check adversarial suite ([backend/evals/adversarial_test.py](backend/evals/adversarial_test.py), **17/17 passed** across all 9 MCP tools including `clear_cart`).
- **Repeated intent templates:** In `data/intents.json`, intents #14–#40 repeat intents #7–#13 across the 6 supported cities.

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — backend, guardrails, simulator, and agent architecture
- [backend/README.md](backend/README.md) — backend quickstart and Docker build
- [backend/docs/MCP_TOOLS.md](backend/docs/MCP_TOOLS.md) — all 9 MCP tools and client config
