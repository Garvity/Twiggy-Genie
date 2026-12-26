"""Shared MCP tool runtime: auth context, rate limit, DB session, and structured errors."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Awaitable, Callable

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.mcpserver.exceptions import ToolError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import user_from_token
from app.core.config import settings
from app.core.db import AsyncSessionLocal
from app.core.errors import AppError, error_envelope
from app.core.redis import check_rate_limit
from app.guardrails import ErrorCode
from app.mcp_server.limits import PerUserRateLimiter, parse_rate_limit
from app.models import User

logger = logging.getLogger(__name__)

_max_req, _window_s = parse_rate_limit(settings.mcp_rate_limit)
_limiter = PerUserRateLimiter(max_requests=_max_req, window_seconds=_window_s)


def _tool_error(code: str, message: str, details: dict | None = None) -> ToolError:
    payload = error_envelope(code, message, details)
    return ToolError(json.dumps(payload))


async def run_for_current_user[T](
    tool_name: str,
    action: Callable[[AsyncSession, User], Awaitable[T]],
) -> T:
    """Resolve authenticated MCP user, enforce rate limit, manage session, map AppError."""
    access = get_access_token()
    if access is None or not access.token:
        raise _tool_error(ErrorCode.UNAUTHORIZED.value, "Missing bearer token.")

    rate_key = access.client_id or access.token[:16]
    redis_allowed = await check_rate_limit(
        f"twiggy:rl:mcp:{rate_key}",
        max_requests=_max_req,
        window_seconds=int(_window_s),
    )
    allowed = redis_allowed if redis_allowed is not None else _limiter.allow(rate_key)
    if not allowed:
        raise _tool_error(
            ErrorCode.RATE_LIMITED.value,
            "MCP rate limit exceeded. Please slow down and try again.",
        )

    started = time.perf_counter()
    try:
        async with AsyncSessionLocal() as session:
            try:
                user = await user_from_token(
                    session,
                    access.token,
                    allowed_kinds=("user", "mcp"),
                )
                result = await action(session, user)
            except Exception:
                await session.rollback()
                raise
    except AppError as exc:
        logger.info("mcp_tool=%s error_code=%s", tool_name, exc.code)
        raise _tool_error(exc.code, exc.message, exc.details) from exc
    except ToolError:
        raise
    except Exception as exc:
        logger.exception("mcp_tool=%s unexpected error: %s", tool_name, exc)
        raise _tool_error(
            ErrorCode.INTERNAL_ERROR.value,
            "An unexpected error occurred.",
        ) from exc

    elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
    logger.info("mcp_tool=%s status=ok elapsed_ms=%s", tool_name, elapsed_ms)
    return result
