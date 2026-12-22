"""Twiggy Genie FastAPI application entry point."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.api.routes import health
from app.core.config import settings
from app.core.db import dispose_db
from app.core.errors import register_exception_handlers

limiter = Limiter(key_func=get_remote_address)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Manage application startup and shutdown."""
    yield
    await dispose_db()


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application."""
    application = FastAPI(
        title="Twiggy Genie API",
        description="Commerce API, deterministic guardrails, and MCP server for Twiggy Genie",
        version="0.1.0",
        lifespan=lifespan,
    )

    application.state.limiter = limiter
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_exception_handlers(application)

    application.include_router(health.router)

    @application.get("/")
    async def root() -> dict[str, str]:
        return {
            "service": "Twiggy Genie API",
            "status": "running",
        }

    return application


app = create_app()
