"""Liveness and database readiness endpoints."""

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.core.db import check_db_connection
from app.core.errors import error_envelope
from app.core.redis import check_redis_connection

router = APIRouter(tags=["health"])


@router.get("/healthz")
async def healthz() -> dict[str, str]:
    """Process liveness probe (does not hit the database)."""
    return {"status": "ok"}


@router.get("/api/health")
async def api_health() -> JSONResponse:
    """Readiness probe verifying PostgreSQL connectivity and reporting Redis status."""
    if not await check_db_connection():
        return JSONResponse(
            status_code=503,
            content=error_envelope("DB_UNAVAILABLE", "Database connection failed."),
        )
    redis_ok = await check_redis_connection()
    redis_status = (
        "not_configured"
        if redis_ok is None
        else ("connected" if redis_ok else "degraded")
    )
    return JSONResponse(
        status_code=200,
        content={
            "status": "healthy",
            "database": "connected",
            "redis": redis_status,
        },
    )
