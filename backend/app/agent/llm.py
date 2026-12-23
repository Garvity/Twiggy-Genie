"""Single model factory for Cloudflare AI Gateway (OpenAI-compatible endpoint only)."""

from __future__ import annotations

from typing import Any

from langchain_openai import ChatOpenAI
from pydantic import SecretStr

from app.core.config import Settings, settings
from app.core.errors import AppError
from app.guardrails import ErrorCode


def _require_cloudflare_config(cfg: Settings) -> tuple[str, str]:
    base_url = cfg.cloudflare_compat_base_url
    token = cfg.cloudflare_api_token.strip()
    if not base_url or not token:
        raise AppError(
            ErrorCode.INTERNAL_ERROR.value,
            (
                "Cloudflare AI Gateway is not configured. Set CLOUDFLARE_ACCOUNT_ID, "
                "CLOUDFLARE_GATEWAY_ID, and CLOUDFLARE_API_TOKEN."
            ),
            status_code=503,
        )
    return base_url, token


def get_chat_model(
    *,
    model_alias: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    streaming: bool = True,
    cfg: Settings = settings,
) -> ChatOpenAI:
    """Create the chat model pointed exclusively at Cloudflare AI Gateway."""
    base_url, token = _require_cloudflare_config(cfg)
    return ChatOpenAI(
        model=model_alias or cfg.cloudflare_model_alias,
        api_key=SecretStr(token),
        base_url=base_url,
        temperature=cfg.ai_temperature if temperature is None else temperature,
        max_completion_tokens=cfg.ai_max_tokens if max_tokens is None else max_tokens,
        streaming=streaming,
    )


def get_mem0_llm_config(*, cfg: Settings = settings) -> dict[str, Any]:
    """OpenAI-compatible Mem0 LLM config routed through Cloudflare AI Gateway."""
    base_url, token = _require_cloudflare_config(cfg)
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


def get_mem0_embedder_config(*, cfg: Settings = settings) -> dict[str, Any]:
    """OpenAI-compatible Mem0 embedder config routed through Cloudflare AI Gateway."""
    base_url, token = _require_cloudflare_config(cfg)
    return {
        "provider": "openai",
        "config": {
            "model": cfg.cloudflare_embed_model,
            "api_key": token,
            "openai_base_url": base_url,
            "embedding_dims": cfg.mem0_embedding_dims,
        },
    }
