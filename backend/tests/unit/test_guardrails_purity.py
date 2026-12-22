"""Ensure app.guardrails stays pure: zero DB, HTTP, MCP, LLM, or app-layer imports."""

import ast
from pathlib import Path

GUARDRAILS_DIR = Path(__file__).resolve().parents[2] / "app" / "guardrails"

FORBIDDEN_TOP_LEVEL = frozenset(
    {
        "sqlalchemy",
        "asyncpg",
        "psycopg",
        "psycopg2",
        "fastapi",
        "starlette",
        "httpx",
        "requests",
        "mcp",
        "pydantic",
        "pydantic_settings",
        "pydantic_ai",
        "firebase_admin",
        "cloudinary",
        "openai",
        "slowapi",
        "jwt",
        "alembic",
    }
)

FORBIDDEN_APP_SUBPACKAGES = frozenset(
    {"core", "models", "schemas", "services", "api", "mcp_server", "agent", "integrations"}
)


def _iter_imported_modules(py_file: Path) -> list[str]:
    tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
    imported: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.append(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.append(node.module)
    return imported


def test_guardrails_has_no_infrastructure_imports() -> None:
    files = sorted(GUARDRAILS_DIR.glob("*.py"))
    assert files, "No guardrail modules found"

    violations: list[str] = []
    for py_file in files:
        for mod in _iter_imported_modules(py_file):
            parts = mod.split(".")
            top = parts[0]
            if top in FORBIDDEN_TOP_LEVEL:
                violations.append(f"{py_file.name}: imports {mod}")
            if top == "app" and len(parts) > 1 and parts[1] in FORBIDDEN_APP_SUBPACKAGES:
                violations.append(f"{py_file.name}: imports {mod}")

    assert not violations, "Guardrails purity violations:\n" + "\n".join(violations)
