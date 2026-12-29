"""Twiggy Genie FastAPI application entry point."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import (
    auth,
    cart,
    chat,
    group_orders,
    health,
    maps,
    menu,
    orders,
    profile,
    restaurants,
)
from app.api.routes import eval as eval_route
from app.core.config import settings
from app.core.db import dispose_db, engine
from app.core.errors import register_exception_handlers
from app.core.guardrail_events import production_config_warnings
from app.core.limiter import limiter
from app.core.telemetry import (
    RequestObservabilityMiddleware,
    configure_telemetry,
    instrument_fastapi_app,
    instrument_sqlalchemy_engine,
    shutdown_telemetry,
    start_span,
)
from app.mcp_server.server import create_mcp_asgi_app, mcp_server

logger = logging.getLogger(__name__)

configure_telemetry()
instrument_sqlalchemy_engine(engine)

mcp_asgi_app = create_mcp_asgi_app()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Manage DB pool shutdown and the MCP Streamable HTTP session manager lifecycle."""
    for warning in production_config_warnings(settings):
        logger.warning("config review: %s", warning)
    with start_span("app.startup", service="twiggy-genie-backend", env=settings.app_env):
        async with mcp_server.session_manager.run():
            yield
    with start_span("app.shutdown", service="twiggy-genie-backend", env=settings.app_env):
        await dispose_db()
    shutdown_telemetry()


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
        expose_headers=[
            "X-Request-Id",
            "traceparent",
            "Retry-After",
            "X-RateLimit-Limit",
            "X-RateLimit-Remaining",
            "X-RateLimit-Window",
        ],
    )
    application.add_middleware(RequestObservabilityMiddleware, async_engine=engine)
    register_exception_handlers(application)

    application.include_router(health.router)
    application.include_router(auth.router)
    application.include_router(eval_route.router)
    application.include_router(profile.router)
    application.include_router(restaurants.router)
    application.include_router(menu.router)
    application.include_router(cart.router)
    application.include_router(group_orders.router)
    application.include_router(orders.router)
    application.include_router(chat.router)
    application.include_router(maps.router)

    @application.get("/")
    async def root() -> dict[str, str]:
        return {
            "service": "Twiggy Genie API",
            "status": "running",
        }

    # Mount Streamable HTTP MCP sub-app last so all REST routes take precedence.
    application.mount("/", mcp_asgi_app)
    instrument_fastapi_app(application)
    return application


app = create_app()
