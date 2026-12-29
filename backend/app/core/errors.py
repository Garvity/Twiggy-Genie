"""Uniform application error type, envelope builder, and FastAPI handlers."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from opentelemetry import trace
from opentelemetry.trace import StatusCode
from slowapi.errors import RateLimitExceeded
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.guardrail_events import LAYER_SERVICE, record_guardrail_event
from app.guardrails.codes import is_guardrail_code

logger = logging.getLogger(__name__)


def _slowapi_retry_after(exc: RateLimitExceeded) -> int | None:
    """Best-effort retry window (seconds) for a SlowAPI limit like '30 per 1 minute'."""
    limit = getattr(exc, "limit", None)
    raw = getattr(limit, "limit", None)
    if raw is None:
        return None
    try:
        _count, _, window = str(raw).partition(" per ")
        amount_str, _, unit = window.strip().partition(" ")
        amount = max(1, int(amount_str))
        unit = unit.strip().rstrip("s").lower()
        seconds = {"second": 1, "minute": 60, "hour": 3600, "day": 86400}.get(unit)
        return amount * seconds if seconds else None
    except (TypeError, ValueError):
        return None


def _tag_span_error(code: str, status_code: int, exc: Exception | None = None) -> None:
    span = trace.get_current_span()
    if span is None or not span.is_recording():
        return
    span.set_attribute("twiggy.error.code", code)
    span.set_attribute("http.response.status_code", status_code)
    if status_code >= 500:
        if exc is not None:
            span.record_exception(exc)
        span.set_status(StatusCode.ERROR, code)


def error_envelope(
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Canonical error shape shared by REST routes and MCP tools."""
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details or {},
        }
    }


class AppError(Exception):
    """Domain or HTTP error carrying a stable machine-readable code."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}


def _rate_limit_headers(details: dict[str, Any]) -> dict[str, str]:
    """Build Retry-After / X-RateLimit-* headers from rate-limit error details."""
    headers: dict[str, str] = {}
    retry_after = details.get("retry_after_seconds")
    if isinstance(retry_after, (int, float)) and retry_after > 0:
        headers["Retry-After"] = str(max(1, int(round(float(retry_after)))))
    limit = details.get("limit")
    if isinstance(limit, int):
        headers["X-RateLimit-Limit"] = str(limit)
    remaining = details.get("remaining")
    if isinstance(remaining, int):
        headers["X-RateLimit-Remaining"] = str(max(0, remaining))
    window = details.get("window_seconds")
    if isinstance(window, (int, float)) and window > 0:
        headers["X-RateLimit-Window"] = str(int(window))
    return headers


def register_exception_handlers(app: FastAPI) -> None:
    """Register uniform JSON error handlers on the FastAPI app."""

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        _tag_span_error(exc.code, exc.status_code, exc)
        if is_guardrail_code(exc.code):
            path = str(getattr(_request, "url", ""))
            record_guardrail_event(
                layer=LAYER_SERVICE,
                code=exc.code,
                allowed=False,
                surface="mcp" if "/mcp" in path else "rest",
            )
        if exc.status_code in (401, 403):
            logger.warning(
                "Auth/authorization failure code=%s status=%d",
                exc.code,
                exc.status_code,
            )
        headers = _rate_limit_headers(exc.details) if exc.status_code == 429 else {}
        return JSONResponse(
            status_code=exc.status_code,
            content=error_envelope(exc.code, exc.message, exc.details),
            headers=headers or None,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        _tag_span_error("VALIDATION_ERROR", 422, exc)
        return JSONResponse(
            status_code=422,
            content=error_envelope(
                code="VALIDATION_ERROR",
                message="Request validation failed.",
                details={"errors": jsonable_encoder(exc.errors())},
            ),
        )

    @app.exception_handler(RateLimitExceeded)
    async def handle_rate_limit(_request: Request, exc: RateLimitExceeded) -> JSONResponse:
        _tag_span_error("RATE_LIMITED", 429, exc)
        window = _slowapi_retry_after(exc)
        headers = {"Retry-After": str(window)} if window is not None else {}
        details: dict[str, Any] = {"limit": str(exc.detail), "scope": "ip"}
        if window is not None:
            details["retry_after_seconds"] = window
        return JSONResponse(
            status_code=429,
            content=error_envelope(
                code="RATE_LIMITED",
                message="Too many requests. Please slow down and try again.",
                details=details,
            ),
            headers=headers or None,
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(
        _request: Request,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        code_map = {
            401: "UNAUTHORIZED",
            403: "FORBIDDEN",
            404: "NOT_FOUND",
            405: "METHOD_NOT_ALLOWED",
            429: "RATE_LIMITED",
        }
        code = code_map.get(exc.status_code, "HTTP_ERROR")
        _tag_span_error(code, exc.status_code, exc)
        message = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
        return JSONResponse(
            status_code=exc.status_code,
            content=error_envelope(code, message),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
        _tag_span_error("INTERNAL_ERROR", 500, exc)
        logger.exception("Unhandled server error: %s", exc)
        return JSONResponse(
            status_code=500,
            content=error_envelope(
                code="INTERNAL_ERROR",
                message="An unexpected error occurred.",
            ),
        )
