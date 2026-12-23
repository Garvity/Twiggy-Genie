"""Unit tests for Cloudflare AI Gateway primary + direct Gemini fallback model factory."""

from __future__ import annotations

import pytest
from langchain_core.runnables.fallbacks import RunnableWithFallbacks
from langchain_core.tools import StructuredTool
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from app.agent.llm import get_chat_model, get_mem0_embedder_config, get_mem0_llm_config
from app.core.config import Settings
from app.core.errors import AppError


class _DummyArgs(BaseModel):
    q: str


def _make_settings(**overrides: object) -> Settings:
    base: dict[str, object] = {
        "DATABASE_URL": "postgresql+asyncpg://twiggy:pw@localhost:5433/twiggy_test",
        "JWT_SECRET": "test-secret",
        "CLOUDFLARE_ACCOUNT_ID": "acct123",
        "CLOUDFLARE_GATEWAY_ID": "twiggy-genie",
        "CLOUDFLARE_API_TOKEN": "cf-token",
        "CLOUDFLARE_MODEL_ALIAS": "custom/twiggy-genie",
        "CLOUDFLARE_EMBED_MODEL": "text-embedding-3-small",
        "GEMINI_API_KEY": "",
        "GEMINI_MODEL": "gemini-2.5-flash",
        "GEMINI_EMBED_MODEL": "gemini-embedding-2-preview",
        "MEM0_HISTORY_DB_PATH": "/data/mem0/history.db",
    }
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


def test_agent_db_url_converts_asyncpg_and_compat_url() -> None:
    cfg = _make_settings()
    assert cfg.agent_database_url == "postgresql://twiggy:pw@localhost:5433/twiggy_test"
    assert (
        cfg.cloudflare_compat_base_url
        == "https://gateway.ai.cloudflare.com/v1/acct123/twiggy-genie/compat"
    )
    assert cfg.effective_mcp_url == "http://localhost:8000/mcp"


def test_model_factory_cloudflare_only() -> None:
    cfg = _make_settings(GEMINI_API_KEY="")
    model = get_chat_model(cfg=cfg)
    assert isinstance(model, ChatOpenAI)
    assert model.model_name == "custom/twiggy-genie"
    assert model.openai_api_base == cfg.cloudflare_compat_base_url

    llm_cfg = get_mem0_llm_config(cfg=cfg)
    embed_cfg = get_mem0_embedder_config(cfg=cfg)
    assert llm_cfg["provider"] == "openai"
    assert llm_cfg["config"]["openai_base_url"] == cfg.cloudflare_compat_base_url
    assert embed_cfg["provider"] == "openai"
    assert embed_cfg["config"]["openai_base_url"] == cfg.cloudflare_compat_base_url
    assert embed_cfg["config"]["embedding_dims"] == 1536


def test_model_factory_attaches_gemini_fallback_with_tools() -> None:
    cfg = _make_settings(GEMINI_API_KEY="gem-key")
    tool = StructuredTool.from_function(
        func=lambda q: q,
        name="dummy_search",
        description="dummy",
        args_schema=_DummyArgs,
    )
    model = get_chat_model(tools=[tool], cfg=cfg)
    assert isinstance(model, RunnableWithFallbacks)
    assert len(model.fallbacks) == 1


def test_model_factory_uses_gemini_when_cloudflare_unset() -> None:
    cfg = _make_settings(CLOUDFLARE_API_TOKEN="", GEMINI_API_KEY="gem-key")
    model = get_chat_model(cfg=cfg)
    assert isinstance(model, ChatGoogleGenerativeAI)
    assert model.model == "gemini-2.5-flash"

    llm_cfg = get_mem0_llm_config(cfg=cfg)
    embed_cfg = get_mem0_embedder_config(cfg=cfg)
    assert llm_cfg["provider"] == "gemini"
    assert llm_cfg["config"]["model"] == "gemini-2.5-flash"
    assert embed_cfg["provider"] == "gemini"
    assert embed_cfg["config"]["model"] == "gemini-embedding-2-preview"
    assert embed_cfg["config"]["embedding_dims"] == 1536


def test_model_factory_fails_clearly_when_neither_provider_configured() -> None:
    cfg = _make_settings(CLOUDFLARE_API_TOKEN="", GEMINI_API_KEY="")
    with pytest.raises(AppError) as exc_info:
        get_chat_model(cfg=cfg)
    assert exc_info.value.status_code == 503
