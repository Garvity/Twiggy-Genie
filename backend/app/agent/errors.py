"""Classify LLM/agent failures into safe, structured client-facing error codes.

Provider exception text is never forwarded to the client: it can contain API keys,
upstream URLs, or internal stack details. Diagnostics are logged server-side only.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

RATE_LIMITED = "RATE_LIMITED"
LLM_QUOTA_EXHAUSTED = "LLM_QUOTA_EXHAUSTED"
AGENT_ERROR = "AGENT_ERROR"
STREAM_ERROR = "STREAM_ERROR"

_QUOTA_MARKERS = (
    "quota",
    "insufficient_quota",
    "insufficient quota",
    "billing",
    "rate limit exceeded for free tier",
    "credits",
)


@dataclass(frozen=True, slots=True)
class AgentErrorInfo:
    code: str
    message: str
    retry_after_seconds: int | None = None

    def sse_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.retry_after_seconds is not None:
            payload["retry_after_seconds"] = self.retry_after_seconds
        return payload


def _class_name(exc: BaseException) -> str:
    return type(exc).__name__


def _is_rate_limit(exc: BaseException) -> bool:
    name = _class_name(exc).lower()
    if "ratelimit" in name or "toomanyrequests" in name:
        return True
    return hasattr(exc, "status_code") and getattr(exc, "status_code", None) == 429


def _is_quota(exc: BaseException) -> bool:
    name = _class_name(exc).lower()
    if "budgetexceeded" in name or "quotaexceeded" in name:
        return True
    text = f"{exc}".lower()
    return any(marker in text for marker in _QUOTA_MARKERS)


def _is_timeout(exc: BaseException) -> bool:
    name = _class_name(exc).lower()
    return "timeout" in name or isinstance(exc, TimeoutError)


def _retry_after_seconds(exc: BaseException) -> int | None:
    """Read a Retry-After hint from the provider response when the provider sent one."""
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    if headers is None:
        return None
    for key in ("retry-after", "Retry-After", "x-ratelimit-reset-requests"):
        raw = headers.get(key) if hasattr(headers, "get") else None
        if raw is None:
            continue
        try:
            value = int(float(str(raw).strip()))
        except (TypeError, ValueError):
            continue
        if value > 0:
            return value
    return None


def classify_agent_error(exc: BaseException) -> AgentErrorInfo:
    """Map a provider/agent exception onto a structured, user-safe error."""
    if _is_quota(exc):
        return AgentErrorInfo(
            code=LLM_QUOTA_EXHAUSTED,
            message=(
                "The assistant's AI provider has run out of quota right now. "
                "Please try again a little later."
            ),
        )
    if _is_rate_limit(exc):
        return AgentErrorInfo(
            code=RATE_LIMITED,
            message=(
                "The assistant is getting too many requests right now. "
                "Please wait a moment and try again."
            ),
            retry_after_seconds=_retry_after_seconds(exc),
        )
    if _is_timeout(exc):
        return AgentErrorInfo(
            code=AGENT_ERROR,
            message="The assistant took too long to respond. Please try again.",
        )
    return AgentErrorInfo(
        code=AGENT_ERROR,
        message="The assistant could not finish this request. Please try again.",
    )
