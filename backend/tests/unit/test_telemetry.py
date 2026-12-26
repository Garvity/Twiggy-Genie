"""Unit tests for Logfire telemetry helpers, privacy scrubbing, and cost tracking."""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.telemetry import (
    RequestObservabilityMiddleware,
    _sanitize_request_id,
    _scrub_string,
    extract_model_name,
    extract_token_usage,
    get_request_telemetry,
    infer_provider_from_model,
    lookup_model_cost,
    scrub_callback,
    set_request_user_context,
)


def _match(path: tuple[str, ...], value: Any) -> SimpleNamespace:
    return SimpleNamespace(path=path, value=value)


def test_scrub_string_redacts_secrets_and_phone_numbers() -> None:
    assert "Bearer [REDACTED]" in _scrub_string("Bearer eyJhbGciOiJIUzI1NiJ9.abc.def")
    assert "key=[REDACTED]" in _scrub_string(
        "https://api.weatherapi.com/v1/current.json?key=supersecret&q=Bengaluru"
    )
    assert "postgresql+asyncpg://twiggy:[REDACTED]@db.example.com:6543/postgres" == _scrub_string(
        "postgresql+asyncpg://twiggy:myStrongPass123@db.example.com:6543/postgres"
    )
    assert "[REDACTED_PHONE]" in _scrub_string("Call customer on +91 9876543210")


def test_scrub_callback_redacts_sensitive_keys_and_llm_content() -> None:
    assert scrub_callback(_match(("headers", "authorization"), "Bearer abc")) == "[REDACTED]"
    assert scrub_callback(_match(("user", "phone"), "9876543210")) == "[REDACTED]"
    assert scrub_callback(_match(("address", "flat_no"), "12B")) == "[REDACTED]"
    assert scrub_callback(_match(("payload", "pincode"), "560001")) == "[REDACTED]"
    assert scrub_callback(_match(("db.statement.parameters",), "secret")) == "[REDACTED]"
    assert scrub_callback(_match(("llm.input_messages",), "hello")) == "[REDACTED_CONTENT]"
    assert scrub_callback(_match(("gen_ai.prompt",), "hi")) == "[REDACTED_CONTENT]"
    assert scrub_callback(_match(("input.value",), "secret prompt")) == "[REDACTED_CONTENT]"
    # Safe metadata passes through untouched.
    assert scrub_callback(_match(("gen_ai.request.model",), "gemini/gemini-3.5-flash-lite")) is None
    assert scrub_callback(_match(("twiggy.db.query_count",), 3)) is None


def test_lookup_model_cost_reports_verified_pricing_only() -> None:
    gemini = lookup_model_cost(
        "gemini/gemini-3.5-flash-lite",
        input_tokens=1000,
        output_tokens=500,
    )
    assert gemini.cost_available is True
    assert gemini.input_cost_usd is not None and gemini.input_cost_usd > 0
    assert gemini.output_cost_usd is not None and gemini.output_cost_usd > 0
    assert gemini.total_cost_usd == gemini.input_cost_usd + gemini.output_cost_usd
    assert gemini.pricing_source is not None

    qwen = lookup_model_cost(
        "groq/qwen/qwen3.8-27b",
        input_tokens=1000,
        output_tokens=500,
    )
    assert qwen.cost_available is True
    assert qwen.total_cost_usd is not None and qwen.total_cost_usd > 0

    # Unmapped models MUST NOT report fabricated $0.00 cost.
    unmapped = lookup_model_cost(
        "groq/unmapped-test-model",
        input_tokens=1000,
        output_tokens=500,
    )
    assert unmapped.cost_available is False
    assert unmapped.total_cost_usd is None

    openrouter = lookup_model_cost(
        "openrouter/google/gemini-2.5-flash",
        input_tokens=1000,
        output_tokens=500,
    )
    assert openrouter.cost_available is False
    assert openrouter.total_cost_usd is None


def test_extract_token_usage_supports_langchain_and_litellm_shapes() -> None:
    lc_msg = SimpleNamespace(
        usage_metadata={"input_tokens": 120, "output_tokens": 45, "total_tokens": 165}
    )
    assert extract_token_usage(lc_msg) == (120, 45, 165)

    meta_msg = SimpleNamespace(
        response_metadata={
            "token_usage": {"prompt_tokens": 80, "completion_tokens": 20, "total_tokens": 100}
        }
    )
    assert extract_token_usage(meta_msg) == (80, 20, 100)

    litellm_resp = SimpleNamespace(
        usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15)
    )
    assert extract_token_usage(litellm_resp) == (10, 5, 15)

    empty_resp = SimpleNamespace()
    assert extract_token_usage(empty_resp) == (None, None, None)


def test_extract_model_name_and_provider_inference() -> None:
    resp = SimpleNamespace(response_metadata={"model_name": "gemini/gemini-3.5-flash-lite"})
    assert extract_model_name(resp) == "gemini/gemini-3.5-flash-lite"
    assert infer_provider_from_model("gemini/gemini-3.5-flash-lite") == "gemini"
    assert infer_provider_from_model("groq/qwen/qwen3.8-27b") == "groq"
    assert infer_provider_from_model("openrouter/google/gemini-3.5-flash-lite") == "openrouter"
    assert infer_provider_from_model("whisper-large-v3-turbo") == "groq"
    assert infer_provider_from_model("jina-embeddings-v3") == "jina"


def test_sanitize_request_id() -> None:
    assert _sanitize_request_id("req-123_abc.4") == "req-123_abc.4"
    generated = _sanitize_request_id("bad header with spaces\r\n")
    assert generated and " " not in generated and "\n" not in generated


def test_request_observability_middleware_echoes_request_id_and_tracks_user() -> None:
    app = FastAPI()
    fake_engine = SimpleNamespace(sync_engine=SimpleNamespace(pool=None))
    app.add_middleware(RequestObservabilityMiddleware, async_engine=fake_engine)  # type: ignore[arg-type]

    seen: dict[str, Any] = {}
    uid = uuid.uuid4()

    @app.get("/ping")
    async def ping() -> dict[str, bool]:
        set_request_user_context(uid, token_kind="user")
        req = get_request_telemetry()
        assert req is not None
        seen["request_id"] = req.request_id
        seen["user_id"] = req.user_id
        seen["token_kind"] = req.token_kind
        return {"ok": True}

    client = TestClient(app)
    resp = client.get("/ping", headers={"X-Request-Id": "client-trace-42"})
    assert resp.status_code == 200
    assert resp.headers.get("x-request-id") == "client-trace-42"
    assert seen["request_id"] == "client-trace-42"
    assert seen["user_id"] == str(uid)
    assert seen["token_kind"] == "user"
