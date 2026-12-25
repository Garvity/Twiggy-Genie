"""Single LiteLLM model factory supporting Groq, OpenRouter, and Gemini.

Chat uses LiteLLM's Router via `ChatLiteLLMRouter` with ordered failover across
whichever providers have API keys configured (`LLM_PROVIDER_ORDER`).
Mem0 extraction uses Mem0's native `"litellm"` provider.
Embeddings remain strictly Jina AI (`jina-embeddings-v3`).
"""

from __future__ import annotations

import logging
import os
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import litellm
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from langchain_litellm import ChatLiteLLMRouter
from litellm import Router

from app.core.config import Settings, settings
from app.core.errors import AppError
from app.guardrails import ErrorCode

# Drop unsupported per-model params (e.g., `temperature` on newer Gemini models)
# across both Router chat calls and Mem0's direct `litellm.completion(...)` calls.
litellm.drop_params = True

logger = logging.getLogger(__name__)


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
    """Build a LiteLLM Router with ordered fallbacks across configured providers."""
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

    fallbacks: list[dict[str, list[str]]] = []
    if len(providers) > 1:
        primary_alias = providers[0].alias
        fallback_aliases = [spec.alias for spec in providers[1:]]
        fallbacks.append({primary_alias: fallback_aliases})

    return Router(
        model_list=model_list,
        fallbacks=fallbacks,
        default_litellm_params={"drop_params": True},
        num_retries=0,
        timeout=cfg.llm_timeout_seconds if timeout is None else timeout,
        allowed_fails=1,
        cooldown_time=30,
        set_verbose=False,
    )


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

    Providers are drawn from `GROQ_API_KEY`, `OPENROUTER_API_KEY`, and `GEMINI_API_KEY`
    in `LLM_PROVIDER_ORDER` sequence.
    """
    providers = get_configured_providers(cfg=cfg)
    if not providers:
        raise AppError(
            ErrorCode.INTERNAL_ERROR.value,
            (
                "No LLM provider configured. Set at least one of "
                "GROQ_API_KEY, OPENROUTER_API_KEY, or GEMINI_API_KEY."
            ),
            status_code=503,
        )

    sync_provider_env(providers)
    router = build_litellm_router(providers, timeout=timeout, cfg=cfg)
    selected_alias = model_alias or providers[0].alias

    logger.info(
        "Initialized LiteLLM router primary=%s (%s) fallbacks=%s",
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
                "GROQ_API_KEY, OPENROUTER_API_KEY, or GEMINI_API_KEY."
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
