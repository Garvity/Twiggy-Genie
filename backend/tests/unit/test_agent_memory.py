"""Unit tests for swappable Mem0 + pgvector + Postgres-history memory layer."""

from __future__ import annotations

import logging
import uuid
from types import SimpleNamespace
from typing import Any

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from app.agent.graph import stream_chat_turn
from app.agent.memory import _FallbackMem0LLM, build_mem0_config, recall, remember
from app.core.config import Settings
from app.models import User


class _FakeMemory:
    def __init__(self, *, fail_search: bool = False, fail_add: bool = False) -> None:
        self.fail_search = fail_search
        self.fail_add = fail_add
        self.added: list[tuple[str, list[dict[str, str]], bool]] = []
        self.searched: list[tuple[str, dict[str, Any], int]] = []
        self.all_fetched: list[tuple[dict[str, Any], int]] = []
        self.by_user: dict[str, list[str]] = {}

    def search(
        self,
        query: str,
        *,
        filters: dict[str, Any] | None = None,
        top_k: int = 8,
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

    def get_all(
        self,
        *,
        filters: dict[str, Any] | None = None,
        top_k: int = 20,
    ) -> dict[str, Any]:
        self.all_fetched.append((filters or {}, top_k))
        uid = (filters or {}).get("user_id", "")
        if uid in self.by_user:
            return {"results": [{"memory": m} for m in self.by_user[uid]]}
        return {
            "results": [
                {"memory": "Prefers spicy South Indian food"},  # duplicate of search
                {"memory": "User's name is Garv; call them Garv"},
                {"memory": "Favourite restaurant is Urban Point 115"},
                {"memory": "Dislikes extremely spicy food"},
            ]
        }

    def add(
        self,
        messages: list[dict[str, str]],
        *,
        user_id: str,
        infer: bool = True,
    ) -> None:
        if self.fail_add:
            raise RuntimeError("write failed")
        self.added.append((user_id, messages, infer))


def test_mem0_config_uses_pgvector_jina_and_no_disk_sqlite() -> None:
    cfg = Settings(
        _env_file=None,
        DATABASE_URL="postgresql+asyncpg://twiggy:pw@localhost:5433/twiggy_test",
        DATABASE_URL_DIRECT="",
        JWT_SECRET="test-secret",
        GEMINI_API_KEY="gem-key",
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


async def test_recall_combines_semantic_and_core_memories_deduplicated() -> None:
    fake = _FakeMemory()
    memories = await recall("user-42", "Hi", top_k=3, client=fake)
    assert memories == [
        "Prefers spicy South Indian food",
        "Orders dinner around 9 PM",
        "User's name is Garv; call them Garv",
        "Favourite restaurant is Urban Point 115",
        "Dislikes extremely spicy food",
    ]
    assert fake.searched == [("Hi", {"user_id": "user-42"}, 3)]
    assert fake.all_fetched == [({"user_id": "user-42"}, 20)]

    saved = await remember(
        "user-42",
        [{"role": "user", "content": "I love masala dosa"}],
        client=fake,
    )
    assert saved is True
    assert fake.added[0][0] == "user-42"
    assert fake.added[0][2] is True


async def test_memory_recall_isolates_users() -> None:
    fake = _FakeMemory()
    fake.by_user = {
        "user-a": ["User's name is Garv"],
        "user-b": ["User's name is Ananya"],
    }
    mem_a = await recall("user-a", "hi", client=fake)
    mem_b = await recall("user-b", "hi", client=fake)
    assert "User's name is Garv" in mem_a
    assert "User's name is Ananya" not in mem_a
    assert "User's name is Ananya" in mem_b
    assert "User's name is Garv" not in mem_b


def test_mem0_fallback_llm_fails_over_to_working_provider() -> None:
    cfg = Settings(
        _env_file=None,
        DATABASE_URL="postgresql+asyncpg://twiggy:pw@localhost:5433/twiggy_test",
        DATABASE_URL_DIRECT="",
        JWT_SECRET="test-secret",
        GROQ_API_KEY="groq-key",
        OPENROUTER_API_KEY="or-key",
        GEMINI_API_KEY="gem-key",
        LLM_PROVIDER_ORDER="groq,openrouter,gemini",
    )  # type: ignore[call-arg]
    attempted: list[str] = []

    class _InnerLLM:
        def __init__(self) -> None:
            self.config = SimpleNamespace(model="groq/llama-3.3-70b-versatile")

        def generate_response(self, *_args: Any, **_kwargs: Any) -> str:
            attempted.append(self.config.model)
            if self.config.model.startswith("gemini/"):
                return '{"facts": ["User name is Garv"]}'
            raise RuntimeError("404 model_not_found")

    fallback = _FallbackMem0LLM(_InnerLLM(), cfg=cfg)
    result = fallback.generate_response([{"role": "user", "content": "My name is Garv"}])
    assert result == '{"facts": ["User name is Garv"]}'
    assert attempted == [
        "groq/llama-3.3-70b-versatile",
        "openrouter/google/gemini-2.5-flash",
        "gemini/gemini-3.5-flash-lite",
    ]
    # Next call tries the proven working model first.
    attempted.clear()
    fallback.generate_response([{"role": "user", "content": "I love masala dosa"}])
    assert attempted == ["gemini/gemini-3.5-flash-lite"]


async def test_shared_memory_persists_from_chat_a_to_chat_b_for_same_user() -> None:
    shared_store: dict[str, list[str]] = {}
    captured_prompts: list[str] = []

    class _CaptureModel:
        def bind_tools(self, _tools: list[Any]) -> _CaptureModel:
            return self

        async def ainvoke(self, messages: list[Any]) -> AIMessage:
            captured_prompts.append(str(messages[0].content))
            return AIMessage(content="Got it, Garv!")

    async def _fake_recall(uid: str, _q: str) -> list[str]:
        return list(shared_store.get(uid, []))

    async def _fake_remember(uid: str, msgs: list[dict[str, str]]) -> bool:
        combined = " ".join(m["content"] for m in msgs)
        if "Garv" in combined:
            shared_store.setdefault(uid, []).append("User's name is Garv; call them Garv.")
        return True

    user = User(
        id=uuid.uuid4(),
        name="Guest",
        address="4B, Indiranagar, Bengaluru",
        city="Bengaluru",
        diet="veg",
        allergens=[],
        default_budget_paise=50_000,
    )
    saver = InMemorySaver()
    model = _CaptureModel()

    # Chat A teaches Genie the user's name.
    _ = [
        ev
        async for ev in stream_chat_turn(
            user=user,
            bearer_token="tok",
            thread_id=f"{user.id}:chat-A",
            message="My name is Garv. Please call me Garv.",
            model=model,
            tools=[],
            checkpointer=saver,
            recall_fn=_fake_recall,
            remember_fn=_fake_remember,
        )
    ]

    # Chat B (completely new thread_id) immediately sees the shared user-level memory.
    _ = [
        ev
        async for ev in stream_chat_turn(
            user=user,
            bearer_token="tok",
            thread_id=f"{user.id}:chat-B",
            message="Hi, recommend dinner!",
            model=model,
            tools=[],
            checkpointer=saver,
            recall_fn=_fake_recall,
            remember_fn=_fake_remember,
        )
    ]
    assert "User's name is Garv; call them Garv." in captured_prompts[1]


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


def test_prompts_and_memory_instructions_cover_english_and_hinglish() -> None:
    from app.agent.memory import MEMORY_INSTRUCTIONS
    from app.agent.prompts import build_system_message

    prompt = build_system_message(
        diet="veg",
        allergens=["peanut"],
        city="Bengaluru",
        budget_inr=400,
        memories=["Favourite restaurant is Urban Point 115"],
    )
    assert "Roman-script Hinglish" in prompt
    assert "NEVER reply in Devanagari" in prompt
    assert "haan" in prompt.lower()
    assert "canonical English" in prompt
    assert "canonical English sentences" in MEMORY_INSTRUCTIONS
    assert "Hinglish" in MEMORY_INSTRUCTIONS


async def test_cross_language_memory_persists_hinglish_to_english_chat() -> None:
    shared_store: dict[str, list[str]] = {}
    captured_prompts: list[str] = []

    class _CaptureModel:
        def bind_tools(self, _tools: list[Any]) -> _CaptureModel:
            return self

        async def ainvoke(self, messages: list[Any]) -> AIMessage:
            captured_prompts.append(str(messages[0].content))
            return AIMessage(content="Noted! Urban Point 115 saved.")

    async def _fake_recall(uid: str, _q: str) -> list[str]:
        return list(shared_store.get(uid, []))

    async def _fake_remember(uid: str, msgs: list[dict[str, str]]) -> bool:
        combined = " ".join(m["content"] for m in msgs)
        if "Urban Point 115" in combined:
            shared_store.setdefault(uid, []).append(
                "Favourite restaurant is Urban Point 115"
            )
        return True

    user = User(
        id=uuid.uuid4(),
        name="Garv",
        address="4B, Indiranagar, Bengaluru",
        city="Bengaluru",
        diet="veg",
        allergens=[],
        default_budget_paise=50_000,
    )
    saver = InMemorySaver()
    model = _CaptureModel()

    # Chat A expresses preference in Hinglish.
    _ = [
        ev
        async for ev in stream_chat_turn(
            user=user,
            bearer_token="tok",
            thread_id=f"{user.id}:hinglish-A",
            message="Mera favourite restaurant Urban Point 115 hai.",
            model=model,
            tools=[],
            checkpointer=saver,
            recall_fn=_fake_recall,
            remember_fn=_fake_remember,
        )
    ]

    # Chat B asks in English and still sees the shared memory.
    _ = [
        ev
        async for ev in stream_chat_turn(
            user=user,
            bearer_token="tok",
            thread_id=f"{user.id}:english-B",
            message="What is my favourite restaurant?",
            model=model,
            tools=[],
            checkpointer=saver,
            recall_fn=_fake_recall,
            remember_fn=_fake_remember,
        )
    ]
    assert "Favourite restaurant is Urban Point 115" in captured_prompts[1]
