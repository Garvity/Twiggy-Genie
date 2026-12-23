"""Single model factory: Cloudflare AI Gateway primary with direct Gemini fallback."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any

from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

from app.core.config import Settings, settings
from app.core.errors import AppError
from app.guardrails import ErrorCode

logger = logging.getLogger(__name__)


def _cloudflare_creds(cfg: Settings) -> tuple[str, str] | None:
    base_url = cfg.cloudflare_compat_base_url
    token = cfg.cloudflare_api_token.strip()
    if base_url and token:
        return base_url, token
    return None


def _gemini_key(cfg: Settings) -> str | None:
    key = cfg.gemini_api_key.strip()
    return key or None


def get_primary_chat_model(
    *,
    model_alias: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    streaming: bool = True,
    cfg: Settings = settings,
) -> ChatOpenAI | None:
    """Build the primary Cloudflare AI Gateway model, or None if unconfigured."""
    creds = _cloudflare_creds(cfg)
    if creds is None:
        return None
    base_url, token = creds
    return ChatOpenAI(
        model=model_alias or cfg.cloudflare_model_alias,
        api_key=SecretStr(token),
        base_url=base_url,
        temperature=cfg.ai_temperature if temperature is None else temperature,
        max_completion_tokens=cfg.ai_max_tokens if max_tokens is None else max_tokens,
        streaming=streaming,
    )


def get_fallback_chat_model(
    *,
    model_name: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    streaming: bool = True,
    cfg: Settings = settings,
) -> ChatGoogleGenerativeAI | None:
    """Build the direct Gemini fallback model, or None if GEMINI_API_KEY is unset."""
    key = _gemini_key(cfg)
    if key is None:
        return None
    return ChatGoogleGenerativeAI(
        model=model_name or cfg.gemini_model,
        google_api_key=SecretStr(key),
        temperature=cfg.ai_temperature if temperature is None else temperature,
        max_tokens=cfg.ai_max_tokens if max_tokens is None else max_tokens,
        streaming=streaming,
    )


def get_chat_model(
    *,
    model_alias: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    streaming: bool = True,
    tools: Sequence[BaseTool] | None = None,
    cfg: Settings = settings,
) -> Runnable[Any, Any]:
    """Return Cloudflare AI Gateway model with automatic Gemini fallback.

    When `tools` are supplied, binds them to BOTH primary and fallback before attaching
    `.with_fallbacks(...)` so tool definitions are preserved on failover.
    """
    primary = get_primary_chat_model(
        model_alias=model_alias,
        temperature=temperature,
        max_tokens=max_tokens,
        streaming=streaming,
        cfg=cfg,
    )
    fallback = get_fallback_chat_model(
        temperature=temperature,
        max_tokens=max_tokens,
        streaming=streaming,
        cfg=cfg,
    )

    if primary is None and fallback is None:
        raise AppError(
            ErrorCode.INTERNAL_ERROR.value,
            (
                "No LLM provider configured. Set Cloudflare AI Gateway vars "
                "(CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_GATEWAY_ID, CLOUDFLARE_API_TOKEN) "
                "or GEMINI_API_KEY."
            ),
            status_code=503,
        )

    tool_list = list(tools) if tools else None

    if primary is not None and fallback is not None:
        bound_primary: Runnable[Any, Any] = (
            primary.bind_tools(tool_list) if tool_list else primary
        )
        bound_fallback: Runnable[Any, Any] = (
            fallback.bind_tools(tool_list) if tool_list else fallback
        )
        return bound_primary.with_fallbacks([bound_fallback])

    if primary is not None:
        return primary.bind_tools(tool_list) if tool_list else primary

    assert fallback is not None
    logger.warning("Cloudflare AI Gateway not configured; using direct Gemini fallback.")
    return fallback.bind_tools(tool_list) if tool_list else fallback


def get_mem0_llm_config(*, cfg: Settings = settings) -> dict[str, Any]:
    """Mem0 LLM config: Cloudflare AI Gateway primary, Gemini fallback."""
    creds = _cloudflare_creds(cfg)
    if creds is not None:
        base_url, token = creds
        return {
            "provider": "openai",
            "config": {
                "model": cfg.cloudflare_model_alias,
                "api_key": token,
                "openai_base_url": base_url,
                "temperature": 0.0,
                "max_tokens": cfg.ai_max_tokens,
            },
        }
    key = _gemini_key(cfg)
    if key is not None:
        return {
            "provider": "gemini",
            "config": {
                "model": cfg.gemini_model,
                "api_key": key,
                "temperature": 0.0,
                "max_tokens": cfg.ai_max_tokens,
            },
        }
    raise AppError(
        ErrorCode.INTERNAL_ERROR.value,
        "No LLM provider configured for Mem0.",
        status_code=503,
    )


def get_mem0_embedder_config(*, cfg: Settings = settings) -> dict[str, Any]:
    """Mem0 embedder config: Cloudflare AI Gateway primary, Gemini fallback."""
    creds = _cloudflare_creds(cfg)
    if creds is not None:
        base_url, token = creds
        return {
            "provider": "openai",
            "config": {
                "model": cfg.cloudflare_embed_model,
                "api_key": token,
                "openai_base_url": base_url,
                "embedding_dims": cfg.mem0_embedding_dims,
            },
        }
    key = _gemini_key(cfg)
    if key is not None:
        return {
            "provider": "gemini",
            "config": {
                "model": cfg.gemini_embed_model,
                "api_key": key,
                "embedding_dims": cfg.mem0_embedding_dims,
            },
        }
    raise AppError(
        ErrorCode.INTERNAL_ERROR.value,
        "No embedder provider configured for Mem0.",
        status_code=503,
    )
