"""Unit tests for swappable Mem0 + pgvector + Postgres-history memory layer."""

from __future__ import annotations

import logging
from typing import Any

import pytest

from app.agent.memory import build_mem0_config, recall, remember
from app.core.config import Settings


class _FakeMemory:
    def __init__(self, *, fail_search: bool = False, fail_add: bool = False) -> None:
        self.fail_search = fail_search
        self.fail_add = fail_add
        self.added: list[tuple[str, list[dict[str, str]]]] = []
        self.searched: list[tuple[str, dict[str, Any], int]] = []

    def search(
        self,
        query: str,
        *,
        filters: dict[str, Any] | None = None,
        top_k: int = 5,
    ) -> dict[str, Any]:
        if self.fail_search:
            raise RuntimeError("pgvector down")
        self.searched.append((query, filters or {}, top_k))
        return {
            "results": [
                {"memory": "Prefers spicy South Indian food"},
                {"memory": "Orders dinner around 9 PM"},
            ]
        }

    def add(self, messages: list[dict[str, str]], *, user_id: str) -> None:
        if self.fail_add:
            raise RuntimeError("write failed")
        self.added.append((user_id, messages))


def test_mem0_config_uses_pgvector_jina_and_no_disk_sqlite() -> None:
    cfg = Settings(
        _env_file=None,
        DATABASE_URL="postgresql+asyncpg://twiggy:pw@localhost:5433/twiggy_test",
        JWT_SECRET="test-secret",
        CLOUDFLARE_ACCOUNT_ID="acct123",
        CLOUDFLARE_GATEWAY_ID="twiggy-genie",
        CLOUDFLARE_API_TOKEN="cf-token",
        JINA_EMBEDDINGS_API_KEY="jina-key",
        MEM0_COLLECTION_NAME="twiggy_memories",
        MEM0_EMBEDDING_DIMS=1024,
    )  # type: ignore[call-arg]
    conf = build_mem0_config(cfg=cfg)
    assert conf["vector_store"]["provider"] == "pgvector"
    assert conf["vector_store"]["config"]["collection_name"] == "twiggy_memories"
    assert conf["vector_store"]["config"]["embedding_model_dims"] == 1024
    assert conf["vector_store"]["config"]["connection_string"] == (
        "postgresql://twiggy:pw@localhost:5433/twiggy_test"
    )
    assert conf["vector_store"]["config"]["hnsw"] is True
    assert conf["embedder"]["config"]["openai_base_url"] == "https://api.jina.ai/v1"
    # Throwaway ':memory:' handle is replaced with PostgresHistoryManager at init time.
    assert conf["history_db_path"] == ":memory:"


async def test_recall_and_remember_key_by_user_id() -> None:
    fake = _FakeMemory()
    memories = await recall("user-42", "spicy dinner", top_k=3, client=fake)
    assert memories == ["Prefers spicy South Indian food", "Orders dinner around 9 PM"]
    assert fake.searched == [("spicy dinner", {"user_id": "user-42"}, 3)]

    saved = await remember(
        "user-42",
        [{"role": "user", "content": "I love masala dosa"}],
        client=fake,
    )
    assert saved is True
    assert fake.added[0][0] == "user-42"


async def test_memory_failures_are_logged_and_never_break_reply(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.ERROR)
    broken = _FakeMemory(fail_search=True, fail_add=True)

    memories = await recall("user-99", "anything", client=broken)
    assert memories == []
    assert any("mem0 recall failed" in rec.message for rec in caplog.records)

    saved = await remember("user-99", [{"role": "user", "content": "hi"}], client=broken)
    assert saved is False
    assert any("mem0 remember failed" in rec.message for rec in caplog.records)
