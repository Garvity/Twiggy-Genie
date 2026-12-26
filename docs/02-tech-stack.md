# Twiggy Genie: Tech Stack

**Verdict:** Python (FastAPI) backend, Supabase Postgres, official MCP Python SDK, Pydantic AI for the ordering agent, LiteLLM multi-provider routing (Groq, OpenRouter, Gemini), Next.js frontend, Logfire traces. LangGraph is optional, for the support workflow only.

The brief says the stack can be **any**. The suggested list is examples, not a whitelist, so frameworks and libraries are allowed.

> **Rule:** pin exact versions on day 1 and verify every API against the pinned version. SDKs change fast.

---

## 1. Backend (build first)

| Layer | Choice | What it is | Why we chose it |
|---|---|---|---|
| Language | Python 3.12 | Programming language | Matches the MCP SDK, Pydantic AI and FastAPI |
| API framework | FastAPI + Uvicorn | Web framework and server | Async, typed, automatic OpenAPI docs |
| Validation | Pydantic v2 | Typed data models | One model set feeds REST, MCP schemas and the agent |
| Database | Postgres on Supabase (pooler) | Hosted relational DB | Arrays, GIN indexes, partial unique indexes |
| ORM | SQLAlchemy 2 (async) + asyncpg | Python to DB mapping | Set `statement_cache_size=0` for the Supabase pooler |
| Migrations | Alembic | Versioned schema changes | 0001 schema, 0002 coupons, 0003 refunds |
| Passwords | argon2-cffi | Password hashing | Modern, safe default |
| Tokens | PyJWT | Signed tokens | One JWT type for users, eval tokens and MCP |
| MCP server | Official `mcp` Python SDK (FastMCP) | MCP implementation | Streamable HTTP, stateless mode, mounted at `/mcp` |
| Rate limiting | slowapi | Request limiter | Protects `POST /api/eval/token` |
| Config | pydantic-settings | Typed environment config | Fails fast on missing settings |
| Packages | uv | Python package manager | Fast, reproducible lockfile |
| Firebase for auth | email and password and google auth | firebase cloud auth | easy to implement auth |
---

## 2. Agent and AI

| Layer | Choice | Why |
|---|---|---|
| Ordering agent | **LangGraph** + `AsyncPostgresSaver` | Stateful graph with tool loop, `interrupt()` approval gate before `place_order`, Postgres short-term memory keyed by `thread_id`, and SSE JSON event streaming. |
| Long-term memory | **Mem0 (open-source `mem0ai`) + `pgvector` + Postgres history** | Keyed by `user_id` behind a swappable `recall()` / `remember()` module; Jina-only embeddings (`jina-embeddings-v3`, `1024` dims); history stored in Postgres (`public.mem0_history` / `mem0_messages`), no SQLite file. |
| LLM routing & providers | **LiteLLM** (`langchain-litellm`) across Groq, OpenRouter, and Gemini | Single model factory (`Router`) with ordered failover via `LLM_PROVIDER_ORDER`. |
| Guardrails | Plain Python (`services/guardrails.py`) | Deterministic, enforced in the service layer |
| Evals | Custom `run_evals.py` + no-LLM `adversarial_test.py` | Ground-truth checks against the DB. `pydantic-evals` is optional |

**Provider routing:** Twiggy Genie routes directly to configured model providers (`groq`, `openrouter`, `gemini`) through LiteLLM's in-process `Router`, with no intermediate AI gateway proxy.

**Two-framework rule:** Pydantic AI runs the short ordering chat. LangGraph (if used) runs the long support workflow. They never drive the same conversation. Both call the same service layer.

---

## 3. Frontend

| Layer | Choice |
|---|---|
| Framework | Next.js (App Router) + TypeScript |
| UI | Tailwind CSS + shadcn/ui |
| Chat | Vercel AI SDK UI (`useChat`) only, no AI SDK Core |
| Charts | Recharts via shadcn charts (Insights page) |
| Data fetching | TanStack Query |
| Live tracking |  WebSocket |
| Design source | Google Stitch |

---

## 4. Quality and operations

| Layer | Choice | Purpose |
|---|---|---|
| Tests | pytest, pytest-asyncio, Hypothesis, httpx | Unit, property and API tests |
| Lint and types | ruff, mypy | Code quality |
| Observability | Logfire | Traces for FastAPI, SQLAlchemy, Pydantic AI |
| LLM analytics | Pydantic Logfire (`logfire.instrument_litellm()` + verified `litellm.model_cost`) | Tokens, latency, and verified cost per call |
| CI | GitHub Actions | Lint, pytest, adversarial suite must be 100% |
| API hosting | Render, Fly or Railway | Long-lived host for SSE and `/mcp` (not Vercel functions) |
| DB hosting | Supabase | Managed Postgres |
| Web hosting | Vercel | Next.js |
| Containers | Docker | Backend image |
| MCP client testing | MCP Inspector, Claude Desktop | Prove M3 works in a real client |

---

## 5. Deliberately not used

| Not used | Reason |
|---|---|
| NeMo Guardrails, Guardrails AI, LLM Guard | Probabilistic, sit in the agent path. Hidden tests bypass the agent, so only service-layer checks count |
| Promptfoo, DeepEval | Built for prompt and text scoring, a poor fit for a stateful tool-using agent |
| Celery, Redis, background workers | The simulator is lazy and computed on read, so nothing dies on a free host |
| Prometheus, Grafana | Too heavy for a hackathon |
| A second LLM gateway (OpenRouter, LiteLLM and so on) | Redundant, adds latency and failure points |
| Supabase Auth and Supabase client SDK | We own auth in FastAPI so the eval token and MCP bearer share one JWT |
| Vercel AI SDK Core, Mastra, OpenAI Agents SDK | Duplicate what Pydantic AI already does |

---

## 6. What each AI SDK is (so you can explain it)

| SDK | Language | What it does | In this project? |
|---|---|---|---|
| Pydantic AI | Python | Agent loop, tools, MCP client, streaming | **Yes**, ordering agent |
| Vercel AI SDK (UI) | TypeScript | `useChat` hooks that render streaming chat and tool calls | **Yes**, frontend only |
| LangGraph | Python and TS | Agent as a graph with state, checkpoints and interrupts | **Optional**, support workflow |
| OpenAI Agents SDK | Python and TS | Lightweight agents, handoffs, tracing | No |
| Mastra | TypeScript | All-in-one TS agent framework | No |

---

## 7. Scope tiers

1. **Must:** schema, seed, auth, guardrails, search, cart, orders, simulator, MCP, deploy, Pydantic AI agent, evals, README, ARCHITECTURE.md.
2. **Should:** Web Socket, streaming UI with tool trace, Logfire, adversarial suite in CI.
3. **Could:** G2 preference memory, analytics dashboard, refund policy, LangGraph support workflow, one bonus feature (group orders or time-of-day suggestions).

---

## 8. Environment variables

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Supabase pooler connection string |
| `JWT_SECRET` | Signing key for all tokens |
| `JWT_TTL` | User token lifetime |
| `CONFIRM_TTL_SECONDS` | Confirmation id lifetime (default 300) |
| `HIGH_VALUE_PAISE` | Acknowledgement threshold (default 200000 = ₹2,000) |
| `SIM_SPEED` | Simulator speed multiplier for demos and evals |
| `EVAL_ENABLED` | Turns `POST /api/eval/token` on or off |
| `GROQ_API_KEY` | Groq provider API key (never committed) |
| `OPENROUTER_API_KEY` | OpenRouter provider API key (never committed) |
| `GEMINI_API_KEY` | Gemini provider API key (never committed) |
| `LLM_PROVIDER_ORDER` | Failover sequence (default `groq,openrouter,gemini`) |
| `LOGFIRE_TOKEN` | Logfire project token |
| `WEB_ORIGIN` | Allowed CORS origin for the Next.js app |


Commit only `.env.example`. Never commit real keys.
