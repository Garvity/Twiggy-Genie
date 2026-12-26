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
from app.core.telemetry import (
    get_request_telemetry,
    record_mcp_tool_metric,
    set_request_user_context,
    start_span,
)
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
    started = time.perf_counter()
    with start_span(f"mcp.tool.{tool_name}", **{"mcp.tool.name": tool_name}) as span:
        access = get_access_token()
        if access is None or not access.token:
            span.set_attribute("twiggy.error.code", ErrorCode.UNAUTHORIZED.value)
            record_mcp_tool_metric(
                tool_name=tool_name,
                status="error",
                duration_ms=(time.perf_counter() - started) * 1000.0,
                error_code=ErrorCode.UNAUTHORIZED.value,
            )
            raise _tool_error(ErrorCode.UNAUTHORIZED.value, "Missing bearer token.")

        if access.subject:
            span.set_attribute("user.id", str(access.subject))
        if access.scopes:
            span.set_attribute("auth.token_kind", str(access.scopes[0]))

        rate_key = access.client_id or access.token[:16]
        redis_allowed = await check_rate_limit(
            f"twiggy:rl:mcp:{rate_key}",
            max_requests=_max_req,
            window_seconds=int(_window_s),
        )
        allowed = redis_allowed if redis_allowed is not None else _limiter.allow(rate_key)
        span.set_attribute(
            "mcp.rate_limit.backend",
            "redis" if redis_allowed is not None else "memory",
        )
        if not allowed:
            span.set_attribute("twiggy.error.code", ErrorCode.RATE_LIMITED.value)
            record_mcp_tool_metric(
                tool_name=tool_name,
                status="rate_limited",
                duration_ms=(time.perf_counter() - started) * 1000.0,
                error_code=ErrorCode.RATE_LIMITED.value,
            )
            raise _tool_error(
                ErrorCode.RATE_LIMITED.value,
                "MCP rate limit exceeded. Please slow down and try again.",
            )

        req_before = get_request_telemetry()
        queries_before = req_before.db_query_count if req_before is not None else 0
        db_ms_before = req_before.db_total_ms if req_before is not None else 0.0

        try:
            async with AsyncSessionLocal() as session:
                try:
                    user = await user_from_token(
                        session,
                        access.token,
                        allowed_kinds=("user", "mcp"),
                    )
                    set_request_user_context(
                        user.id,
                        token_kind=str(access.scopes[0]) if access.scopes else None,
                    )
                    result = await action(session, user)
                except Exception:
                    await session.rollback()
                    raise
        except AppError as exc:
            elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
            span.set_attribute("twiggy.error.code", exc.code)
            span.set_attribute("mcp.tool.status", "app_error")
            span.set_attribute("mcp.tool.elapsed_ms", elapsed_ms)
            record_mcp_tool_metric(
                tool_name=tool_name,
                status="app_error",
                duration_ms=elapsed_ms,
                error_code=exc.code,
            )
            logger.info("mcp_tool=%s error_code=%s elapsed_ms=%s", tool_name, exc.code, elapsed_ms)
            raise _tool_error(exc.code, exc.message, exc.details) from exc
        except ToolError:
            elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
            span.set_attribute("mcp.tool.status", "tool_error")
            record_mcp_tool_metric(
                tool_name=tool_name,
                status="tool_error",
                duration_ms=elapsed_ms,
                error_code="TOOL_ERROR",
            )
            raise
        except Exception as exc:
            elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
            span.set_attribute("twiggy.error.code", ErrorCode.INTERNAL_ERROR.value)
            span.set_attribute("mcp.tool.status", "error")
            record_mcp_tool_metric(
                tool_name=tool_name,
                status="error",
                duration_ms=elapsed_ms,
                error_code=ErrorCode.INTERNAL_ERROR.value,
            )
            logger.exception("mcp_tool=%s unexpected error: %s", tool_name, exc)
            raise _tool_error(
                ErrorCode.INTERNAL_ERROR.value,
                "An unexpected error occurred.",
            ) from exc

        elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
        req_after = get_request_telemetry()
        if req_after is not None:
            span.set_attribute("twiggy.db.query_count", req_after.db_query_count - queries_before)
            span.set_attribute(
                "twiggy.db.total_ms",
                round(req_after.db_total_ms - db_ms_before, 2),
            )
        span.set_attribute("mcp.tool.status", "ok")
        span.set_attribute("mcp.tool.elapsed_ms", elapsed_ms)
        record_mcp_tool_metric(
            tool_name=tool_name,
            status="ok",
            duration_ms=elapsed_ms,
        )
        logger.info("mcp_tool=%s status=ok elapsed_ms=%s", tool_name, elapsed_ms)
        return result
