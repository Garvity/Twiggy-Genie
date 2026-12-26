# Twiggy Genie — Backend Quickstart

FastAPI Commerce API, pure deterministic safety guardrails, lazy order lifecycle simulator, and remote Streamable HTTP MCP server (`/mcp`).

## Requirements
- Python 3.12+
- `uv`
- Docker (for local test Postgres) or Supabase Postgres

## Local Setup

```bash
cd backend
cp .env.example .env      # fill DATABASE_URL, DATABASE_URL_DIRECT, JWT_SECRET
uv sync --all-groups
docker compose up -d      # local Postgres on port 5433
uv run alembic upgrade head
uv run python -m scripts.audit_data
uv run python -m scripts.seed
uv run uvicorn app.main:app --reload
```

## Checks & Tests

```bash
uv run ruff check app scripts evals tests
uv run mypy app scripts evals tests
uv run pytest -v
```

## Live Smoke Test, Adversarial `/mcp` Suite & M6 Evals

With the server running on `http://localhost:8000`:

```bash
uv run python -m scripts.smoke_test --base-url http://localhost:8000 --token <mcp_jwt>
uv run python -m evals.adversarial_test --base-url http://localhost:8000
uv run python -m evals.run_evals --limit 25
```

## Docker Build (from repo root)

```bash
docker build -f backend/Dockerfile -t twiggy-genie-api .
```

See [docs/MCP_TOOLS.md](docs/MCP_TOOLS.md) for the 9 MCP tools and client configuration (MCP Inspector, Claude Desktop, Cursor).
