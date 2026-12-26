"""Unit tests for LiteLLM multi-provider LLM factory and Jina-only embeddings config."""

from __future__ import annotations

import litellm
import pytest
from langchain_core.runnables import RunnableBinding
from langchain_core.tools import StructuredTool
from langchain_litellm import ChatLiteLLMRouter
from pydantic import BaseModel

from app.agent.llm import (
    get_chat_model,
    get_configured_providers,
    get_mem0_embedder_config,
    get_mem0_llm_config,
)
from app.core.config import Settings
from app.core.errors import AppError


class _DummyArgs(BaseModel):
    q: str


def _make_settings(**overrides: object) -> Settings:
    base: dict[str, object] = {
        "DATABASE_URL": "postgresql+asyncpg://twiggy:pw@localhost:5433/twiggy_test",
        "DATABASE_URL_DIRECT": "",
        "JWT_SECRET": "test-secret",
        "LLM_PROVIDER_ORDER": "gemini,openrouter,groq",
        "GEMINI_API_KEY": "gem-key",
        "GEMINI_MODEL": "gemini-3.5-flash-lite",
        "OPENROUTER_API_KEY": "or-key",
        "OPENROUTER_MODEL": "openrouter/google/gemini-3.5-flash-lite",
        "GROQ_API_KEY": "groq-key",
        "GROQ_MODEL": "groq/qwen/qwen3.8-27b",
        "JINA_EMBEDDINGS_API_KEY": "jina-key",
        "JINA_EMBED_MODEL": "jina-embeddings-v3",
        "JINA_EMBED_BASE_URL": "https://api.jina.ai/v1",
        "MEM0_EMBEDDING_DIMS": 1024,
    }
    base.update(overrides)
    return Settings(_env_file=None, **base)  # type: ignore[arg-type,call-arg]


def test_agent_db_url_converts_asyncpg_and_mcp_url() -> None:
    cfg = _make_settings()
    assert cfg.agent_database_url == "postgresql://twiggy:pw@localhost:5433/twiggy_test"
    assert cfg.effective_mcp_url == "http://localhost:8000/mcp"


def test_provider_order_and_prefix_normalization() -> None:
    cfg = _make_settings(
        LLM_PROVIDER_ORDER="openrouter,gemini,groq",
        GROQ_MODEL="qwen/qwen3.8-27b",
        GEMINI_MODEL="gemini-3.5-flash-lite",
    )
    providers = get_configured_providers(cfg=cfg)
    assert [p.name for p in providers] == ["openrouter", "gemini", "groq"]
    assert providers[1].model == "gemini/gemini-3.5-flash-lite"
    assert providers[2].model == "groq/qwen/qwen3.8-27b"


def test_model_factory_builds_litellm_router_with_fallbacks() -> None:
    cfg = _make_settings()
    model = get_chat_model(cfg=cfg)
    assert litellm.drop_params is True
    assert isinstance(model, ChatLiteLLMRouter)
    assert model.model_name == "twiggy-gemini"
    assert len(model.router.registry().all()) == 3
    assert model.router.settings().fallbacks == [
        {"twiggy-gemini": ["twiggy-openrouter", "twiggy-groq"]},
        {"twiggy-openrouter": ["twiggy-groq"]},
    ]

    llm_cfg = get_mem0_llm_config(cfg=cfg)
    assert llm_cfg["provider"] == "litellm"
    assert llm_cfg["config"]["model"] == "gemini/gemini-3.5-flash-lite"

    embed_cfg = get_mem0_embedder_config(cfg=cfg)
    assert embed_cfg["provider"] == "openai"
    assert embed_cfg["config"]["openai_base_url"] == "https://api.jina.ai/v1"
    assert embed_cfg["config"]["model"] == "jina-embeddings-v3"
    assert embed_cfg["config"]["embedding_dims"] == 1024


def test_model_factory_binds_tools_with_partial_providers() -> None:
    cfg = _make_settings(GROQ_API_KEY="", OPENROUTER_API_KEY="", GEMINI_API_KEY="gem-key")
    tool = StructuredTool.from_function(
        func=lambda q: q,
        name="dummy_search",
        description="dummy",
        args_schema=_DummyArgs,
    )
    model = get_chat_model(tools=[tool], cfg=cfg)
    assert isinstance(model, RunnableBinding)
    assert isinstance(model.bound, ChatLiteLLMRouter)
    assert model.bound.model_name == "twiggy-gemini"
    assert not model.bound.router.settings().fallbacks


def test_embedder_fails_clearly_when_jina_key_missing() -> None:
    cfg = _make_settings(JINA_EMBEDDINGS_API_KEY="")
    with pytest.raises(AppError) as exc_info:
        get_mem0_embedder_config(cfg=cfg)
    assert exc_info.value.status_code == 503
    assert "JINA_EMBEDDINGS_API_KEY" in exc_info.value.message


def test_model_factory_fails_clearly_when_no_provider_configured() -> None:
    cfg = _make_settings(GROQ_API_KEY="", OPENROUTER_API_KEY="", GEMINI_API_KEY="")
    with pytest.raises(AppError) as exc_info:
        get_chat_model(cfg=cfg)
    assert exc_info.value.status_code == 503
    with pytest.raises(AppError) as mem_exc:
        get_mem0_llm_config(cfg=cfg)
    assert mem_exc.value.status_code == 503
