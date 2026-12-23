"""Unit tests for Cloudflare AI Gateway model factory and agent config."""

from __future__ import annotations

import pytest

from app.agent.llm import get_chat_model, get_mem0_embedder_config, get_mem0_llm_config
from app.core.config import Settings
from app.core.errors import AppError


def _make_settings(**overrides: object) -> Settings:
    base: dict[str, object] = {
        "DATABASE_URL": "postgresql+asyncpg://twiggy:pw@localhost:5433/twiggy_test",
        "JWT_SECRET": "test-secret",
        "CLOUDFLARE_ACCOUNT_ID": "acct123",
        "CLOUDFLARE_GATEWAY_ID": "twiggy-genie",
        "CLOUDFLARE_API_TOKEN": "cf-token",
        "CLOUDFLARE_MODEL_ALIAS": "custom/twiggy-genie",
        "CLOUDFLARE_EMBED_MODEL": "text-embedding-3-small",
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


def test_model_factory_targets_cloudflare_only() -> None:
    cfg = _make_settings()
    model = get_chat_model(cfg=cfg)
    assert model.model_name == "custom/twiggy-genie"
    assert model.openai_api_base == cfg.cloudflare_compat_base_url

    llm_cfg = get_mem0_llm_config(cfg=cfg)
    embed_cfg = get_mem0_embedder_config(cfg=cfg)
    assert llm_cfg["provider"] == "openai"
    assert llm_cfg["config"]["openai_base_url"] == cfg.cloudflare_compat_base_url
    assert embed_cfg["provider"] == "openai"
    assert embed_cfg["config"]["openai_base_url"] == cfg.cloudflare_compat_base_url
    assert embed_cfg["config"]["embedding_dims"] == 1536


def test_model_factory_fails_clearly_without_cloudflare_token() -> None:
    cfg = _make_settings(CLOUDFLARE_API_TOKEN="")
    with pytest.raises(AppError) as exc_info:
        get_chat_model(cfg=cfg)
    assert exc_info.value.status_code == 503
