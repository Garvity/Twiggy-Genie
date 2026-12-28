"""Deterministic unit tests for LiteLLM multi-provider failover, retry policy, and cost."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import litellm
import pytest

from app.agent.llm import (
    _FallbackTelemetryLogger,
    build_allowed_fails_policy,
    build_fallback_chain,
    build_litellm_router,
    build_retry_policy,
    get_chat_model,
    get_configured_providers,
    register_litellm_callbacks,
)
from app.core.config import Settings
from app.core.telemetry import extract_provider_cost, lookup_model_cost


def _cfg(**overrides: object) -> Settings:
    base: dict[str, object] = {
        "DATABASE_URL": "postgresql+asyncpg://twiggy:pw@localhost:5433/twiggy_test",
        "DATABASE_URL_DIRECT": "",
        "JWT_SECRET": "test-secret",
        "LLM_PROVIDER_ORDER": "gemini,openrouter,groq",
        "LLM_TRANSIENT_RETRIES": 1,
        "LLM_COOLDOWN_SECONDS": 30,
        "GEMINI_API_KEY": "gem-key",
        "GEMINI_MODEL": "gemini/gemini-3.5-flash-lite",
        "OPENROUTER_API_KEY": "or-key",
        "OPENROUTER_MODEL": "openrouter/google/gemini-3.5-flash-lite",
        "GROQ_API_KEY": "groq-key",
        "GROQ_MODEL": "groq/qwen/qwen3.8-27b",
    }
    base.update(overrides)
    return Settings(_env_file=None, **base)  # type: ignore[arg-type,call-arg]


def test_default_provider_priority_and_cascading_fallback_chain() -> None:
    providers = get_configured_providers(cfg=_cfg())
    assert [(p.name, p.model) for p in providers] == [
        ("gemini", "gemini/gemini-3.5-flash-lite"),
        ("openrouter", "openrouter/google/gemini-3.5-flash-lite"),
        ("groq", "groq/qwen/qwen3.8-27b"),
    ]
    assert build_fallback_chain(providers) == [
        {"twiggy-gemini": ["twiggy-openrouter", "twiggy-groq"]},
        {"twiggy-openrouter": ["twiggy-groq"]},
    ]


def test_missing_api_key_skips_only_that_provider() -> None:
    providers = get_configured_providers(cfg=_cfg(OPENROUTER_API_KEY=""))
    assert [p.name for p in providers] == ["gemini", "groq"]
    assert build_fallback_chain(providers) == [{"twiggy-gemini": ["twiggy-groq"]}]


def test_retry_policy_retries_transient_only_never_400_401_404() -> None:
    policy = build_retry_policy(cfg=_cfg(LLM_TRANSIENT_RETRIES=1))
    assert policy.RateLimitErrorRetries == 1
    assert policy.TimeoutErrorRetries == 1
    assert policy.InternalServerErrorRetries == 1
    assert policy.ServiceUnavailableErrorRetries == 1
    assert policy.BadRequestErrorRetries == 0
    assert policy.AuthenticationErrorRetries == 0
    assert policy.ContentPolicyViolationErrorRetries == 0
    assert policy.NotFoundErrorRetries == 0
    assert policy.DefaultRetries == 0

    fails = build_allowed_fails_policy()
    assert fails.BadRequestErrorAllowedFails == 1000
    assert fails.AuthenticationErrorAllowedFails == 1
    assert fails.RateLimitErrorAllowedFails == 1


def test_router_registers_callback_once_and_bounds_fallbacks() -> None:
    providers = get_configured_providers(cfg=_cfg())
    register_litellm_callbacks()
    register_litellm_callbacks()
    count = sum(isinstance(cb, _FallbackTelemetryLogger) for cb in litellm.callbacks)
    assert count == 1

    router = build_litellm_router(providers, cfg=_cfg())
    assert router.max_fallbacks == 2
    assert router.num_retries == 0
    assert router.settings().cooldown_time == 30


async def test_router_primary_success_does_not_fallback() -> None:
    providers = get_configured_providers(cfg=_cfg())
    router = build_litellm_router(providers, cfg=_cfg(LLM_TRANSIENT_RETRIES=0))
    called: list[str] = []

    async def _fake_acompletion(*args: object, **kwargs: object) -> object:
        called.append(str(kwargs.get("model")))
        return SimpleNamespace(
            id="ok-1",
            model=kwargs.get("model"),
            choices=[SimpleNamespace(message=SimpleNamespace(role="assistant", content="OK"))],
            usage=SimpleNamespace(prompt_tokens=10, completion_tokens=2, total_tokens=12),
        )

    with patch("litellm.acompletion", side_effect=_fake_acompletion):
        resp = await router.acompletion(
            model="twiggy-gemini",
            messages=[{"role": "user", "content": "hi"}],
        )
    assert resp.choices[0].message.content == "OK"
    assert called == ["gemini/gemini-3.5-flash-lite"]


@pytest.mark.parametrize(
    "exc_factory",
    [
        lambda: litellm.RateLimitError("429", llm_provider="gemini", model="gemini-3.5-flash-lite"),
        lambda: litellm.Timeout("timeout", model="gemini-3.5-flash-lite", llm_provider="gemini"),
        lambda: litellm.InternalServerError(
            "500", llm_provider="gemini", model="gemini-3.5-flash-lite"
        ),
        lambda: litellm.AuthenticationError(
            "401", llm_provider="gemini", model="gemini-3.5-flash-lite"
        ),
    ],
)
async def test_router_falls_back_gemini_to_openrouter_on_errors(
    exc_factory: object,
) -> None:
    providers = get_configured_providers(cfg=_cfg())
    router = build_litellm_router(providers, cfg=_cfg(LLM_TRANSIENT_RETRIES=0))
    called: list[str] = []

    async def _fake_acompletion(*args: object, **kwargs: object) -> object:
        m = str(kwargs.get("model"))
        called.append(m)
        if m.startswith("gemini/"):
            raise exc_factory()  # type: ignore[operator]
        return SimpleNamespace(
            id="fb-1",
            model=m,
            choices=[SimpleNamespace(message=SimpleNamespace(role="assistant", content="from OR"))],
            usage=SimpleNamespace(prompt_tokens=10, completion_tokens=3, total_tokens=13),
        )

    with patch("litellm.acompletion", side_effect=_fake_acompletion):
        resp = await router.acompletion(
            model="twiggy-gemini",
            messages=[{"role": "user", "content": "hi"}],
        )
    assert resp.choices[0].message.content == "from OR"
    assert called[0] == "gemini/gemini-3.5-flash-lite"
    assert "openrouter/google/gemini-3.5-flash-lite" in called


async def test_router_cascades_gemini_openrouter_to_groq_and_handles_all_down() -> None:
    providers = get_configured_providers(cfg=_cfg())
    router = build_litellm_router(providers, cfg=_cfg(LLM_TRANSIENT_RETRIES=0))
    called: list[str] = []

    async def _fake_only_groq(*args: object, **kwargs: object) -> object:
        m = str(kwargs.get("model"))
        called.append(m)
        if not m.startswith("groq/"):
            raise litellm.ServiceUnavailableError("503", llm_provider="x", model=m)
        return SimpleNamespace(
            id="fb-groq",
            model=m,
            choices=[
                SimpleNamespace(message=SimpleNamespace(role="assistant", content="from Groq"))
            ],
            usage=SimpleNamespace(prompt_tokens=12, completion_tokens=4, total_tokens=16),
        )

    with patch("litellm.acompletion", side_effect=_fake_only_groq):
        resp = await router.acompletion(
            model="twiggy-gemini",
            messages=[{"role": "user", "content": "hi"}],
        )
    assert resp.choices[0].message.content == "from Groq"
    assert "groq/qwen/qwen3.8-27b" in called

    router_all_down = build_litellm_router(providers, cfg=_cfg(LLM_TRANSIENT_RETRIES=0))

    async def _fake_all_fail(*args: object, **kwargs: object) -> object:
        raise litellm.ServiceUnavailableError("503", llm_provider="x", model=str(kwargs["model"]))

    with patch("litellm.acompletion", side_effect=_fake_all_fail):
        with pytest.raises(litellm.ServiceUnavailableError):
            await router_all_down.acompletion(
                model="twiggy-gemini",
                messages=[{"role": "user", "content": "hi"}],
            )


def test_cached_router_is_reused_and_rebuilt_when_config_changes() -> None:
    from app.agent.llm import get_cached_router, reset_router_cache

    reset_router_cache()
    providers = get_configured_providers(cfg=_cfg())
    first = get_cached_router(providers, cfg=_cfg())
    second = get_cached_router(providers, cfg=_cfg())
    assert first is second

    # Provider cooldown state lives on the Router, so it survives across chat turns.
    first.cooldown_cache.add_deployment_to_cooldown(
        model_id="twiggy-gemini",
        original_exception=Exception("429 Too Many Requests"),
        exception_status=429,
        cooldown_time=30,
    )
    # The shared cache object is what carries cooldown state between turns.
    assert second.cooldown_cache is first.cooldown_cache

    changed = get_configured_providers(cfg=_cfg(LLM_COOLDOWN_SECONDS=45))
    rebuilt = get_cached_router(changed, cfg=_cfg(LLM_COOLDOWN_SECONDS=45))
    assert rebuilt is not first
    assert rebuilt.settings().cooldown_time == 45
    reset_router_cache()


async def test_get_chat_model_shares_one_router_per_configuration() -> None:
    from app.agent.llm import reset_router_cache

    reset_router_cache()
    cfg = _cfg()
    first = get_chat_model(cfg=cfg)
    second = get_chat_model(cfg=cfg)
    assert first.router is second.router  # type: ignore[attr-defined]
    reset_router_cache()


def test_extract_provider_cost_reads_openrouter_billed_usage_cost() -> None:
    openrouter_resp = SimpleNamespace(
        usage=SimpleNamespace(
            prompt_tokens=3,
            completion_tokens=1,
            total_tokens=4,
            cost=3.4e-06,
            cost_details={
                "upstream_inference_cost": 3.4e-06,
                "upstream_inference_prompt_cost": 9e-07,
                "upstream_inference_completions_cost": 2.5e-06,
            },
        )
    )
    cost = extract_provider_cost(openrouter_resp)
    assert cost is not None
    assert cost.cost_available is True
    assert cost.input_cost_usd == 9e-07
    assert cost.output_cost_usd == 2.5e-06
    assert cost.total_cost_usd == 3.4e-06
    assert cost.pricing_source == "provider_reported_usage.cost"

    # When neither provider cost nor model_cost map exists -> still unavailable (never $0.00).
    assert extract_provider_cost(SimpleNamespace()) is None
    assert lookup_model_cost(
        "openrouter/google/gemini-3.5-flash-lite",
        input_tokens=100,
        output_tokens=50,
    ).cost_available is False
