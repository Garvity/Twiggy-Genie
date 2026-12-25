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

## Quick Test MCP Token

You can mint an isolated sandbox bearer token from the UI at **`http://localhost:3000/connect`** or via `curl`:

```bash
curl -s -X POST http://localhost:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Response: `{"token": "<jwt>"}`. Use `Authorization: Bearer <jwt>` with Claude Desktop, Cursor, or MCP Inspector (`http://localhost:8000/mcp`).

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

**Live smoke test & adversarial `/mcp` suite** (from `backend/` with backend running):

```bash
uv run python -m scripts.smoke_test --base-url http://localhost:8000
uv run python -m evals.adversarial_test --base-url http://localhost:8000
```

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — backend, guardrails, simulator, and agent architecture
- [backend/README.md](backend/README.md) — backend quickstart and Docker build
- [backend/docs/MCP_TOOLS.md](backend/docs/MCP_TOOLS.md) — exact 8 MCP tools and client config
