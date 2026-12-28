"""Single LiteLLM model factory supporting Gemini, OpenRouter, and Groq.

Chat uses LiteLLM's Router via `ChatLiteLLMRouter` with bounded retry/backoff policy,
cascading failover across configured providers (`LLM_PROVIDER_ORDER`:
default `gemini,openrouter,groq`), and Logfire-compatible fallback logging.
Mem0 extraction uses Mem0's native `"litellm"` provider.
Embeddings remain strictly Jina AI (`jina-embeddings-v3`).
"""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import litellm
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from langchain_litellm import ChatLiteLLMRouter
from litellm import Router
from litellm.integrations.custom_logger import CustomLogger
from litellm.types.router import AllowedFailsPolicy, RetryPolicy

from app.core.config import Settings, settings
from app.core.errors import AppError
from app.core.telemetry import infer_provider_from_model, record_llm_usage, start_span
from app.guardrails import ErrorCode

# Drop unsupported per-model params (e.g., `temperature` on newer Gemini models)
# across both Router chat calls and Mem0's direct `litellm.completion(...)` calls.
litellm.drop_params = True

logger = logging.getLogger(__name__)

_callback_lock = threading.Lock()
_callback_registered = False

# LiteLLM Router keeps provider cooldown/failure state, so it must outlive a single turn.
# Keyed by the provider/timeout/retry configuration so a config change rebuilds it.
_router_lock = threading.Lock()
_router_cache: dict[tuple[Any, ...], Router] = {}


class _FallbackTelemetryLogger(CustomLogger):
    """Record metadata-only provider failure / retry attempts in Logfire (no keys or prompts)."""

    def _record_failure(self, kwargs: dict[str, Any], start_time: Any, end_time: Any) -> None:
        model = str(kwargs.get("model") or "unknown")
        exc = kwargs.get("exception")
        error_type = type(exc).__name__ if exc is not None else "UnknownError"
        duration_ms = 0.0
        if start_time is not None and end_time is not None:
            try:
                duration_ms = max(0.0, (end_time - start_time).total_seconds() * 1000.0)
            except Exception:
                duration_ms = 0.0
        provider = infer_provider_from_model(model)
        logger.warning(
            "LLM provider attempt failed provider=%s model=%s error=%s duration_ms=%.1f",
            provider,
            model,
            error_type,
            duration_ms,
        )
        with start_span(
            "llm.provider_attempt_failed",
            **{
                "gen_ai.system": provider,
                "gen_ai.request.model": model,
                "error.type": error_type,
                "twiggy.llm.duration_ms": round(duration_ms, 2),
            },
        ) as span:
            record_llm_usage(
                span=span,
                model=model,
                provider=provider,
                purpose="router_attempt",
                duration_ms=duration_ms,
                status="error",
                error_type=error_type,
            )

    def log_failure_event(
        self,
        kwargs: dict[str, Any],
        _response_obj: Any,
        start_time: Any,
        end_time: Any,
    ) -> None:
        self._record_failure(kwargs, start_time, end_time)

    async def async_log_failure_event(
        self,
        kwargs: dict[str, Any],
        _response_obj: Any,
        start_time: Any,
        end_time: Any,
    ) -> None:
        self._record_failure(kwargs, start_time, end_time)


def register_litellm_callbacks() -> None:
    """Register metadata-only fallback logger once on LiteLLM."""
    global _callback_registered
    with _callback_lock:
        if _callback_registered:
            return
        if not any(isinstance(cb, _FallbackTelemetryLogger) for cb in litellm.callbacks):
            litellm.callbacks.append(_FallbackTelemetryLogger())
        _callback_registered = True


def build_retry_policy(*, cfg: Settings = settings) -> RetryPolicy:
    """Return bounded retry policy: retry transient errors once; never retry 400/401/404."""
    transient = max(0, int(cfg.llm_transient_retries))
    return RetryPolicy(
        RateLimitErrorRetries=transient,
        TimeoutErrorRetries=transient,
        InternalServerErrorRetries=transient,
        ServiceUnavailableErrorRetries=transient,
        BadRequestErrorRetries=0,
        AuthenticationErrorRetries=0,
        ContentPolicyViolationErrorRetries=0,
        NotFoundErrorRetries=0,
        DefaultRetries=0,
    )


def build_allowed_fails_policy() -> AllowedFailsPolicy:
    """Cool down failing providers fast without cooling down healthy ones on client 400s."""
    return AllowedFailsPolicy(
        BadRequestErrorAllowedFails=1000,
        ContentPolicyViolationErrorAllowedFails=1000,
        AuthenticationErrorAllowedFails=1,
        RateLimitErrorAllowedFails=1,
        TimeoutErrorAllowedFails=1,
        InternalServerErrorAllowedFails=1,
        ServiceUnavailableErrorAllowedFails=1,
        NotFoundErrorAllowedFails=1,
    )


def build_fallback_chain(providers: Sequence[LiteLLMProviderSpec]) -> list[dict[str, list[str]]]:
    """Build cascading fallbacks: [p0 -> (p1, p2), p1 -> (p2), ...]."""
    chain: list[dict[str, list[str]]] = []
    for idx in range(len(providers) - 1):
        current = providers[idx].alias
        remaining = [spec.alias for spec in providers[idx + 1 :]]
        chain.append({current: remaining})
    return chain


@dataclass(frozen=True, slots=True)
class LiteLLMProviderSpec:
    name: str
    alias: str
    model: str
    api_key: str
    env_var: str


def _ensure_prefix(model: str, prefix: str) -> str:
    cleaned = model.strip()
    if not cleaned:
        return cleaned
    return cleaned if cleaned.startswith(f"{prefix}/") else f"{prefix}/{cleaned}"


def get_configured_providers(*, cfg: Settings = settings) -> list[LiteLLMProviderSpec]:
    """Return enabled LiteLLM providers ordered by `cfg.llm_provider_order`."""
    candidates: dict[str, LiteLLMProviderSpec | None] = {
        "gemini": (
            LiteLLMProviderSpec(
                name="gemini",
                alias="twiggy-gemini",
                model=_ensure_prefix(cfg.gemini_model, "gemini"),
                api_key=cfg.gemini_api_key.strip(),
                env_var="GEMINI_API_KEY",
            )
            if cfg.gemini_api_key.strip()
            else None
        ),
        "openrouter": (
            LiteLLMProviderSpec(
                name="openrouter",
                alias="twiggy-openrouter",
                model=_ensure_prefix(cfg.openrouter_model, "openrouter"),
                api_key=cfg.openrouter_api_key.strip(),
                env_var="OPENROUTER_API_KEY",
            )
            if cfg.openrouter_api_key.strip()
            else None
        ),
        "groq": (
            LiteLLMProviderSpec(
                name="groq",
                alias="twiggy-groq",
                model=_ensure_prefix(cfg.groq_model, "groq"),
                api_key=cfg.groq_api_key.strip(),
                env_var="GROQ_API_KEY",
            )
            if cfg.groq_api_key.strip()
            else None
        ),
    }

    ordered: list[LiteLLMProviderSpec] = []
    seen: set[str] = set()
    for raw_name in cfg.llm_provider_order.split(","):
        name = raw_name.strip().lower()
        if not name or name in seen:
            continue
        seen.add(name)
        spec = candidates.get(name)
        if spec is not None:
            ordered.append(spec)
    return ordered


def sync_provider_env(providers: Sequence[LiteLLMProviderSpec]) -> None:
    """Mirror configured provider keys into os.environ for LiteLLM/Mem0."""
    for spec in providers:
        if spec.api_key and not os.environ.get(spec.env_var):
            os.environ[spec.env_var] = spec.api_key


def build_litellm_router(
    providers: Sequence[LiteLLMProviderSpec],
    *,
    timeout: float | None = None,
    cfg: Settings = settings,
) -> Router:
    """Build a LiteLLM Router with bounded retry policy and cascading fallbacks."""
    register_litellm_callbacks()
    model_list: list[dict[str, Any]] = [
        {
            "model_name": spec.alias,
            "litellm_params": {
                "model": spec.model,
                "api_key": spec.api_key,
            },
        }
        for spec in providers
    ]

    fallbacks = build_fallback_chain(providers)

    return Router(
        model_list=model_list,
        fallbacks=fallbacks,
        default_litellm_params={"drop_params": True},
        num_retries=0,
        max_fallbacks=max(0, len(providers) - 1),
        retry_policy=build_retry_policy(cfg=cfg),
        allowed_fails_policy=build_allowed_fails_policy(),
        timeout=cfg.llm_timeout_seconds if timeout is None else timeout,
        allowed_fails=1,
        cooldown_time=cfg.llm_cooldown_seconds,
        set_verbose=False,
    )


def _router_signature(
    providers: Sequence[LiteLLMProviderSpec],
    *,
    timeout: float | None,
    cfg: Settings,
) -> tuple[Any, ...]:
    return (
        tuple((p.name, p.alias, p.model, p.api_key) for p in providers),
        cfg.llm_timeout_seconds if timeout is None else float(timeout),
        int(cfg.llm_transient_retries),
        int(cfg.llm_cooldown_seconds),
    )


def get_cached_router(
    providers: Sequence[LiteLLMProviderSpec],
    *,
    timeout: float | None = None,
    cfg: Settings = settings,
) -> Router:
    """Return the process-wide Router for this configuration, building it once.

    Reusing one Router keeps LiteLLM provider cooldown state across turns, so a
    provider that just failed is not hammered again on the very next message.
    """
    signature = _router_signature(providers, timeout=timeout, cfg=cfg)
    with _router_lock:
        cached = _router_cache.get(signature)
        if cached is not None:
            return cached
        router = build_litellm_router(providers, timeout=timeout, cfg=cfg)
        # Configuration changed: drop stale routers instead of leaking them.
        _router_cache.clear()
        _router_cache[signature] = router
        return router


def reset_router_cache() -> None:
    """Forget cached routers (used by unit tests and config reloads)."""
    with _router_lock:
        _router_cache.clear()


def get_chat_model(
    *,
    model_alias: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    streaming: bool = True,
    timeout: float | None = None,
    tools: Sequence[BaseTool] | None = None,
    cfg: Settings = settings,
) -> Runnable[Any, Any]:
    """Return a LiteLLM Router chat model with ordered provider failover.

    Providers are drawn from `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, and `GROQ_API_KEY`
    in `LLM_PROVIDER_ORDER` sequence (default: gemini -> openrouter -> groq).
    """
    providers = get_configured_providers(cfg=cfg)
    if not providers:
        raise AppError(
            ErrorCode.INTERNAL_ERROR.value,
            (
                "No LLM provider configured. Set at least one of "
                "GEMINI_API_KEY, OPENROUTER_API_KEY, or GROQ_API_KEY."
            ),
            status_code=503,
        )

    sync_provider_env(providers)
    router = get_cached_router(providers, timeout=timeout, cfg=cfg)
    selected_alias = model_alias or providers[0].alias

    logger.debug(
        "Using LiteLLM router primary=%s (%s) fallbacks=%s",
        selected_alias,
        providers[0].model,
        [p.model for p in providers[1:]],
    )

    chat_model = ChatLiteLLMRouter(
        router=router,
        model_name=selected_alias,
        temperature=cfg.ai_temperature if temperature is None else temperature,
        max_tokens=cfg.ai_max_tokens if max_tokens is None else max_tokens,
        streaming=streaming,
    )

    if tools:
        return chat_model.bind_tools(list(tools))
    return chat_model


def get_mem0_llm_config(*, cfg: Settings = settings) -> dict[str, Any]:
    """Mem0 LLM config using Mem0's native LiteLLM provider."""
    providers = get_configured_providers(cfg=cfg)
    if not providers:
        raise AppError(
            ErrorCode.INTERNAL_ERROR.value,
            (
                "No LLM provider configured for Mem0. Set at least one of "
                "GEMINI_API_KEY, OPENROUTER_API_KEY, or GROQ_API_KEY."
            ),
            status_code=503,
        )

    sync_provider_env(providers)
    primary = providers[0]
    return {
        "provider": "litellm",
        "config": {
            "model": primary.model,
            "temperature": 0.0,
            "max_tokens": cfg.ai_max_tokens,
        },
    }


def get_mem0_embedder_config(*, cfg: Settings = settings) -> dict[str, Any]:
    """Mem0 embedder config: Jina AI embeddings ONLY."""
    api_key = cfg.jina_embeddings_api_key.strip()
    if not api_key:
        raise AppError(
            ErrorCode.INTERNAL_ERROR.value,
            "Jina embeddings are not configured. Set JINA_EMBEDDINGS_API_KEY.",
            status_code=503,
        )
    return {
        "provider": "openai",
        "config": {
            "model": cfg.jina_embed_model,
            "api_key": api_key,
            "openai_base_url": cfg.jina_embed_base_url.rstrip("/"),
            "embedding_dims": cfg.mem0_embedding_dims,
        },
    }
