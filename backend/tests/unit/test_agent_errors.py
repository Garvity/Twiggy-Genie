"""Unit tests for structured LLM/provider error classification."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

import litellm

from app.agent.errors import (
    AGENT_ERROR,
    LLM_QUOTA_EXHAUSTED,
    RATE_LIMITED,
    classify_agent_error,
)


def test_rate_limit_error_is_classified_with_retry_hint() -> None:
    exc = litellm.RateLimitError(
        "429 Too Many Requests",
        llm_provider="gemini",
        model="gemini-3.5-flash-lite",
    )
    # The provider response is async-litellm's `Response`; a stub is enough here.
    cast(Any, exc).response = SimpleNamespace(headers={"retry-after": "12"})

    info = classify_agent_error(exc)
    assert info.code == RATE_LIMITED
    assert info.retry_after_seconds == 12
    payload = info.sse_payload()
    assert payload["retry_after_seconds"] == 12
    # Provider text is never echoed back to the client.
    assert "429 Too Many Requests" not in info.message


def test_quota_exhaustion_is_its_own_code() -> None:
    exc = litellm.RateLimitError(
        "insufficient_quota: You exceeded your current quota",
        llm_provider="openrouter",
        model="openrouter/google/gemini-3.5-flash-lite",
    )
    info = classify_agent_error(exc)
    assert info.code == LLM_QUOTA_EXHAUSTED
    assert info.retry_after_seconds is None
    assert "retry_after_seconds" not in info.sse_payload()


def test_rate_limit_without_known_retry_does_not_invent_one() -> None:
    exc = litellm.RateLimitError(
        "rate limited",
        llm_provider="groq",
        model="groq/qwen/qwen3.8-27b",
    )
    info = classify_agent_error(exc)
    assert info.code == RATE_LIMITED
    assert info.retry_after_seconds is None
    assert info.sse_payload() == {"code": RATE_LIMITED, "message": info.message}


def test_timeout_is_agent_error_with_generic_message() -> None:
    info = classify_agent_error(TimeoutError("socket read timed out"))
    assert info.code == AGENT_ERROR
    assert "too long" in info.message.lower()
    assert "socket read timed out" not in info.message


def test_unexpected_provider_error_never_leaks_raw_text() -> None:
    exc = RuntimeError("provider said: api_key=sk-secret-value exploded")
    info = classify_agent_error(exc)
    assert info.code == AGENT_ERROR
    assert "sk-secret-value" not in info.message
    assert "provider said" not in info.message
