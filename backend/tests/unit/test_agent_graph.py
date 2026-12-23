"""Unit tests for LangGraph approval interrupt gate and /api/chat SSE route."""

from __future__ import annotations

import json
import uuid
from typing import Any

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langchain_core.tools import StructuredTool
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel

from app.agent.graph import stream_chat_turn
from app.main import app
from app.models import User


class _StubPlaceArgs(BaseModel):
    confirmation_id: str
    ack_high_value: bool = False


class _StubModel:
    """Deterministic fake LLM: first calls place_order, then summarizes after tool result."""

    def __init__(self) -> None:
        self.calls = 0

    def bind_tools(self, _tools: list[Any]) -> _StubModel:
        return self

    async def ainvoke(self, _messages: list[Any]) -> AIMessage:
        self.calls += 1
        if self.calls == 1:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call_1",
                        "name": "place_order",
                        "args": {"confirmation_id": "conf-123"},
                    }
                ],
            )
        return AIMessage(content="Order step completed.")


def _parse_sse(raw_events: list[str]) -> list[tuple[str, dict[str, Any]]]:
    parsed: list[tuple[str, dict[str, Any]]] = []
    for chunk in raw_events:
        event_name = ""
        data_raw = ""
        for line in chunk.strip().splitlines():
            if line.startswith("event:"):
                event_name = line[6:].strip()
            elif line.startswith("data:"):
                data_raw = line[5:].strip()
        if event_name and data_raw:
            parsed.append((event_name, json.loads(data_raw)))
    return parsed


async def test_place_order_interrupts_before_executing_and_runs_on_approve() -> None:
    executed: list[dict[str, Any]] = []

    async def _fake_place(confirmation_id: str, ack_high_value: bool = False) -> str:
        executed.append({"confirmation_id": confirmation_id, "ack_high_value": ack_high_value})
        return json.dumps({"id": "ord-1", "status": "PLACED"})

    tool = StructuredTool.from_function(
        coroutine=_fake_place,
        name="place_order",
        description="Place order",
        args_schema=_StubPlaceArgs,
    )
    user = User(
        id=uuid.uuid4(),
        name="Garv",
        city="Bengaluru",
        diet="veg",
        allergens=["peanut"],
        default_budget_paise=50_000,
    )
    saver = InMemorySaver()
    model = _StubModel()
    remembered: list[tuple[str, list[dict[str, str]]]] = []

    async def _fake_recall(_uid: str, _q: str) -> list[str]:
        return ["Likes spicy dosa"]

    async def _fake_remember(uid: str, msgs: list[dict[str, str]]) -> bool:
        remembered.append((uid, msgs))
        return True

    # Turn 1: agent attempts place_order -> MUST interrupt, tool MUST NOT run.
    turn1_raw = [
        ev
        async for ev in stream_chat_turn(
            user=user,
            bearer_token="tok",
            thread_id="thread-1",
            message="Order it now",
            model=model,
            tools=[tool],
            checkpointer=saver,
            recall_fn=_fake_recall,
            remember_fn=_fake_remember,
        )
    ]
    turn1 = _parse_sse(turn1_raw)
    assert executed == []
    assert any(name == "preview" and data.get("approval_required") is True for name, data in turn1)
    assert turn1[-1] == ("done", {"thread_id": "thread-1", "status": "awaiting_approval"})

    # Turn 2: explicit approval resumes -> tool executes ONCE with ack_high_value.
    turn2_raw = [
        ev
        async for ev in stream_chat_turn(
            user=user,
            bearer_token="tok",
            thread_id="thread-1",
            approve=True,
            ack_high_value=True,
            model=model,
            tools=[tool],
            checkpointer=saver,
            recall_fn=_fake_recall,
            remember_fn=_fake_remember,
        )
    ]
    turn2 = _parse_sse(turn2_raw)
    assert executed == [{"confirmation_id": "conf-123", "ack_high_value": True}]
    assert any(name == "tool_result" and data["name"] == "place_order" for name, data in turn2)
    assert turn2[-1] == ("done", {"thread_id": "thread-1", "status": "completed"})


async def test_decline_prevents_place_order_execution() -> None:
    executed = False

    async def _fake_place(confirmation_id: str, ack_high_value: bool = False) -> str:
        nonlocal executed
        executed = True
        return json.dumps({"id": "ord-x", "status": "PLACED"})

    tool = StructuredTool.from_function(
        coroutine=_fake_place,
        name="place_order",
        description="Place order",
        args_schema=_StubPlaceArgs,
    )
    user = User(
        id=uuid.uuid4(),
        name="Garv",
        city="Bengaluru",
        diet="veg",
        allergens=[],
        default_budget_paise=50_000,
    )
    saver = InMemorySaver()
    model = _StubModel()

    async def _noop_recall(_uid: str, _q: str) -> list[str]:
        return []

    async def _noop_remember(_uid: str, _msgs: list[dict[str, str]]) -> bool:
        return True

    _ = [
        ev
        async for ev in stream_chat_turn(
            user=user,
            bearer_token="tok",
            thread_id="thread-decline",
            message="Order it",
            model=model,
            tools=[tool],
            checkpointer=saver,
            recall_fn=_noop_recall,
            remember_fn=_noop_remember,
        )
    ]
    turn2_raw = [
        ev
        async for ev in stream_chat_turn(
            user=user,
            bearer_token="tok",
            thread_id="thread-decline",
            approve=False,
            model=model,
            tools=[tool],
            checkpointer=saver,
            recall_fn=_noop_recall,
            remember_fn=_noop_remember,
        )
    ]
    turn2 = _parse_sse(turn2_raw)
    assert executed is False
    assert any(
        name == "tool_result" and data["result"].get("error", {}).get("code") == "USER_DECLINED"
        for name, data in turn2
    )


def test_chat_endpoint_requires_auth() -> None:
    client = TestClient(app)
    res = client.post("/api/chat", json={"message": "hi"})
    assert res.status_code == 401
