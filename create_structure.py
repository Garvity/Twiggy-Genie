"""Create the Twiggy Genie backend skeleton.

Run from the repo root:
    python scaffold_backend.py            # core files only (Phases 0 to 6)
    python scaffold_backend.py --later    # also create agent, evals, extras (Phases 7 to 11)

Safe to re-run: existing files are never overwritten.
"""
import sys
from pathlib import Path

CORE = [
    # --- app core ---
    "backend/app/__init__.py",
    "backend/app/main.py",          # FastAPI app, routers, CORS, /healthz, mounts /mcp
    "backend/app/config.py",        # typed settings (pydantic-settings)
    "backend/app/db.py",            # async engine + session (statement_cache_size=0)
    "backend/app/security.py",      # argon2 hash/verify, JWT encode/decode
    "backend/app/errors.py",        # error codes, AppError, exception handlers

    # --- models (SQLAlchemy tables) ---
    "backend/app/models/__init__.py",
    "backend/app/models/base.py",
    "backend/app/models/user.py",
    "backend/app/models/catalog.py",        # restaurants, dishes
    "backend/app/models/cart.py",           # carts, cart_items
    "backend/app/models/order.py",          # orders, order_items, order_events
    "backend/app/models/confirmation.py",   # order_confirmations
    "backend/app/models/chat.py",           # chat_sessions

    # --- schemas (Pydantic, reused by REST and MCP) ---
    "backend/app/schemas/__init__.py",
    "backend/app/schemas/common.py",        # error envelope, enums
    "backend/app/schemas/auth.py",
    "backend/app/schemas/profile.py",
    "backend/app/schemas/restaurant.py",
    "backend/app/schemas/menu.py",
    "backend/app/schemas/cart.py",
    "backend/app/schemas/order.py",

    # --- guardrails (PURE functions: no DB, no HTTP, no LLM) ---
    "backend/app/guardrails/__init__.py",
    "backend/app/guardrails/codes.py",          # error code enum + Result type
    "backend/app/guardrails/allergens.py",
    "backend/app/guardrails/diet.py",
    "backend/app/guardrails/availability.py",
    "backend/app/guardrails/budget.py",         # budget warning + 2,000 rupee ack
    "backend/app/guardrails/injection.py",      # sanitizer for restaurant text

    # --- services (all business rules, own the DB transactions) ---
    "backend/app/services/__init__.py",
    "backend/app/services/auth_service.py",
    "backend/app/services/profile_service.py",
    "backend/app/services/restaurant_service.py",   # dish-aware search
    "backend/app/services/menu_service.py",
    "backend/app/services/cart_service.py",
    "backend/app/services/confirmation_service.py", # preview + atomic consume
    "backend/app/services/order_service.py",        # place, track, cancel
    "backend/app/services/simulator.py",            # lazy order lifecycle
    "backend/app/services/geo.py",                  # haversine + ETA

    # --- REST API ---
    "backend/app/api/__init__.py",
    "backend/app/api/deps.py",                      # current_user dependency
    "backend/app/api/routes/__init__.py",
    "backend/app/api/routes/health.py",
    "backend/app/api/routes/auth.py",
    "backend/app/api/routes/profile.py",
    "backend/app/api/routes/eval.py",               # POST /api/eval/token (contract)
    "backend/app/api/routes/restaurants.py",
    "backend/app/api/routes/menu.py",
    "backend/app/api/routes/cart.py",
    "backend/app/api/routes/orders.py",             # includes SSE events

    # --- MCP server (named mcp_server to avoid clashing with the `mcp` SDK) ---
    "backend/app/mcp_server/__init__.py",
    "backend/app/mcp_server/server.py",
    "backend/app/mcp_server/auth.py",               # JWT TokenVerifier
    "backend/app/mcp_server/tools/__init__.py",
    "backend/app/mcp_server/tools/restaurant_tools.py",
    "backend/app/mcp_server/tools/menu_tools.py",
    "backend/app/mcp_server/tools/cart_tools.py",
    "backend/app/mcp_server/tools/order_tools.py",

    # --- integrations (offline image pipeline, not used at request time) ---
    "backend/app/integrations/__init__.py",
    "backend/app/integrations/image_search.py",     # stock-photo API client
    "backend/app/integrations/cloudinary.py",       # upload helper
    "backend/app/integrations/firebase.py",         # Firebase Admin SDK init

    # --- migrations (Alembic) ---
    "backend/alembic.ini",
    "backend/alembic/env.py",
    "backend/alembic/versions/.gitkeep",

    # --- data (provided files go here, unchanged) ---
    "backend/data/.gitkeep",

    # --- scripts ---
    "backend/scripts/seed.py",              # idempotent import, runs the sanitizer
    "backend/scripts/audit_data.py",        # validates dataset, counts flagged rows
    "backend/scripts/smoke_test.py",        # eval token + /mcp call against a live URL
    "backend/scripts/fetch_images.py",      # one-off: find, upload to Cloudinary, write data/images.json

    # --- tests ---
    "backend/tests/conftest.py",
    "backend/tests/unit/test_guardrails.py",
    "backend/tests/unit/test_injection.py",
    "backend/tests/unit/test_geo.py",
    "backend/tests/unit/test_simulator.py",
    "backend/tests/integration/test_auth_api.py",
    "backend/tests/integration/test_restaurants_api.py",
    "backend/tests/integration/test_cart_api.py",
    "backend/tests/integration/test_confirmation.py",
    "backend/tests/integration/test_orders_api.py",
    "backend/tests/integration/test_isolation.py",
    "backend/tests/integration/test_mcp.py",

    # --- docs and root files ---
    "backend/docs/MCP_TOOLS.md",
    "backend/Dockerfile",
    "backend/.dockerignore",
    "backend/.python-version",
    "backend/.gitignore",
    "backend/.env.example",
    "backend/pyproject.toml",
    "backend/README.md",
    "README.md",                    # the one judges read
    "ARCHITECTURE.md",              # required by the brief
    ".github/workflows/ci.yml",
]

LATER = [
    # --- refunds (Phase 11e) ---
    "backend/app/schemas/refund.py",
    "backend/app/services/refund_service.py",
    "backend/app/api/routes/refunds.py",
    "backend/tests/unit/test_refunds.py",

    # --- analytics and pricing (Phase 11d) ---
    "backend/app/schemas/analytics.py",
    "backend/app/services/pricing.py",
    "backend/app/services/analytics_service.py",
    "backend/app/api/routes/analytics.py",
    "backend/scripts/seed_demo_history.py",

    # --- Genie agent (Phase 7) ---
    "backend/app/agent/__init__.py",
    "backend/app/agent/llm.py",
    "backend/app/agent/prompts.py",
    "backend/app/agent/agent.py",
    "backend/app/api/routes/chat.py",

    # --- evals (Phase 8) ---
    "backend/evals/intents.json",
    "backend/evals/checkers.py",
    "backend/evals/run_evals.py",
    "backend/evals/adversarial_test.py",
    "backend/evals/report.py",

    # --- extras ---
    
    "backend/app/services/voice_service.py",
    "backend/app/api/routes/voice.py",
    "backend/app/observability.py",
    "backend/app/api/routes/stats.py",
]

# GITIGNORE = """.env
# .venv/
# __pycache__/
# *.pyc
# .pytest_cache/
# .mypy_cache/
# .ruff_cache/
# """

# ENV_EXAMPLE = """# --- required ---
# DATABASE_URL=postgresql+asyncpg://postgres.<ref>:<password>@<host>.pooler.supabase.com:6543/postgres
# DATABASE_URL_DIRECT=postgresql+asyncpg://postgres.<ref>:<password>@<host>.pooler.supabase.com:5432/postgres
# JWT_SECRET=change-me-generate-with-openssl-rand-hex-32

# # --- app ---
# APP_ENV=local
# PUBLIC_BASE_URL=http://localhost:8000
# WEB_ORIGIN=http://localhost:3000
# LOG_LEVEL=INFO
# DEFAULT_TZ=Asia/Kolkata

# # --- auth and limits ---
# JWT_TTL_SECONDS=86400
# EVAL_ENABLED=true
# EVAL_TOKEN_TTL_SECONDS=3600
# EVAL_RATE_LIMIT=60/minute
# MCP_RATE_LIMIT=120/minute

# # --- ordering rules ---
# CONFIRM_TTL_SECONDS=300
# HIGH_VALUE_PAISE=200000
# MAX_QTY_PER_LINE=20
# MAX_QTY_PER_CART=50
# ENFORCE_OPEN_HOURS=false
# TRAVEL_MIN_PER_KM=3
# TRAVEL_BASE_MIN=5
# SIM_SPEED=1

# # --- llm (agent and evals) ---
# GEMINI_API_KEY=
# LLM_MODEL=
# LLM_FALLBACK_MODEL=
# LLM_BASE_URL=
# CF_AIG_TOKEN=
# LLM_CACHE_ENABLED=false
# LLM_TEMPERATURE=0
# LLM_PRICE_IN_PER_M=
# LLM_PRICE_OUT_PER_M=

# # --- images (used only by scripts/fetch_images.py, not needed at runtime) ---
# CLOUDINARY_URL=
# PEXELS_API_KEY=

# # --- optional ---
# LOGFIRE_TOKEN=
# VOICE_TICKET_TTL_SECONDS=60
# DEMO_USER_EMAIL=
# DEMO_USER_PASSWORD=
# """

# STARTER = {
#     "backend/.gitignore": GITIGNORE,
#     "backend/.env.example": ENV_EXAMPLE,
#     "backend/.python-version": "3.12\n",
# }


def create_structure(include_later: bool = False) -> None:
    files = CORE + (LATER if include_later else [])
    created = 0
    for name in files:
        path = Path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            continue
        # path.write_text(STARTER.get(name, ""), encoding="utf-8")
        created += 1
    print("Twiggy Genie backend structure ready.")
    print(f"Files listed: {len(files)} | newly created: {created}")
    if not include_later:
        print("Run with --later to add agent, evals and extras when you reach Phase 7+.")


if __name__ == "__main__":
    create_structure(include_later="--later" in sys.argv)