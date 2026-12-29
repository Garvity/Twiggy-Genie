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
        address="4B, Indiranagar, Bengaluru",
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
            pending_action="place_order",
            action_id="call_1",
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
        address="4B, Indiranagar, Bengaluru",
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


class _StubAddArgs(BaseModel):
    dish_id: str
    qty: int = 1
    mode: str = "add"
    replace_cart: bool = False


class _ScriptedModel:
    """Deterministic LLM stub that replays a scripted list of AIMessages."""

    def __init__(self, responses: list[AIMessage]) -> None:
        self._responses = list(responses)
        self.calls = 0

    def bind_tools(self, _tools: list[Any]) -> _ScriptedModel:
        return self

    async def ainvoke(self, _messages: list[Any]) -> AIMessage:
        idx = self.calls
        self.calls += 1
        return self._responses[idx]


async def test_off_topic_request_declined_without_calling_model() -> None:
    model = _ScriptedModel([])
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
    recall_called = False

    async def _fake_recall(_uid: str, _q: str) -> list[str]:
        nonlocal recall_called
        recall_called = True
        return []

    async def _noop_remember(_uid: str, _msgs: list[dict[str, str]]) -> bool:
        return True

    raw = [
        ev
        async for ev in stream_chat_turn(
            user=user,
            bearer_token="tok",
            thread_id="thread-offtopic",
            message="provide me a python script to add 2 numbers",
            model=model,
            tools=[],
            checkpointer=saver,
            recall_fn=_fake_recall,
            remember_fn=_noop_remember,
        )
    ]
    events = _parse_sse(raw)
    assert model.calls == 0
    assert recall_called is False
    text = "".join(data.get("delta", "") for name, data in events if name == "text")
    assert "food ordering" in text.lower()
    assert events[-1] == ("done", {"thread_id": "thread-offtopic", "status": "completed"})


async def test_same_restaurant_add_produces_no_question() -> None:
    async def _fake_add(
        dish_id: str, qty: int = 1, mode: str = "add", replace_cart: bool = False
    ) -> str:
        return json.dumps(
            {
                "restaurant_name": "Urban Point 115",
                "items": [{"dish_id": "d1", "name": "Chilli Paneer", "qty": 1}],
                "existing_items_note": "Already in your cart: 1x Veg Hakka Noodles.",
            }
        )

    tool = StructuredTool.from_function(
        coroutine=_fake_add,
        name="add_to_cart",
        description="Add dish to cart",
        args_schema=_StubAddArgs,
    )
    model = _ScriptedModel(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call_same",
                        "name": "add_to_cart",
                        "args": {"dish_id": "d1", "qty": 1},
                    }
                ],
            ),
            AIMessage(
                content=(
                    "Added Chilli Paneer to your cart. "
                    "Your cart already had 1x Veg Hakka Noodles from Urban Point 115."
                )
            ),
        ]
    )
    user = User(
        id=uuid.uuid4(),
        name="Garv",
        address="4B, Indiranagar, Bengaluru",
        city="Bengaluru",
        diet="veg",
        allergens=[],
        default_budget_paise=50_000,
    )

    async def _noop_recall(_uid: str, _q: str) -> list[str]:
        return []

    async def _noop_remember(_uid: str, _msgs: list[dict[str, str]]) -> bool:
        return True

    raw = [
        ev
        async for ev in stream_chat_turn(
            user=user,
            bearer_token="tok",
            thread_id="thread-same-rest",
            message="Add Chilli Paneer",
            model=model,
            tools=[tool],
            checkpointer=InMemorySaver(),
            recall_fn=_noop_recall,
            remember_fn=_noop_remember,
        )
    ]
    events = _parse_sse(raw)
    reply = "".join(data.get("delta", "") for name, data in events if name == "text")
    assert "?" not in reply
    assert "Veg Hakka Noodles" in reply


async def test_mismatch_add_asks_single_question_naming_current_restaurant() -> None:
    async def _fake_add(
        dish_id: str, qty: int = 1, mode: str = "add", replace_cart: bool = False
    ) -> str:
        return json.dumps(
            {
                "error": {
                    "code": "CART_RESTAURANT_MISMATCH",
                    "message": "Your cart currently has items from Urban Point 115.",
                    "details": {"current_restaurant_name": "Urban Point 115"},
                }
            }
        )

    tool = StructuredTool.from_function(
        coroutine=_fake_add,
        name="add_to_cart",
        description="Add dish to cart",
        args_schema=_StubAddArgs,
    )
    model = _ScriptedModel(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call_mismatch",
                        "name": "add_to_cart",
                        "args": {"dish_id": "d2", "qty": 1},
                    }
                ],
            ),
            AIMessage(
                content=(
                    "Your cart currently has items from Urban Point 115 — "
                    "would you like to replace it with a new cart?"
                )
            ),
        ]
    )
    user = User(
        id=uuid.uuid4(),
        name="Garv",
        address="4B, Indiranagar, Bengaluru",
        city="Bengaluru",
        diet="veg",
        allergens=[],
        default_budget_paise=50_000,
    )

    async def _noop_recall(_uid: str, _q: str) -> list[str]:
        return []

    async def _noop_remember(_uid: str, _msgs: list[dict[str, str]]) -> bool:
        return True

    raw = [
        ev
        async for ev in stream_chat_turn(
            user=user,
            bearer_token="tok",
            thread_id="thread-mismatch",
            message="Add masala dosa from Sagar Ratna",
            model=model,
            tools=[tool],
            checkpointer=InMemorySaver(),
            recall_fn=_noop_recall,
            remember_fn=_noop_remember,
        )
    ]
    events = _parse_sse(raw)
    reply = "".join(data.get("delta", "") for name, data in events if name == "text")
    assert reply.count("?") == 1
    assert "Urban Point 115" in reply


async def test_hinglish_off_topic_returns_hinglish_refusal_without_model() -> None:
    model = _ScriptedModel([])
    user = User(
        id=uuid.uuid4(),
        name="Garv",
        address="4B, Indiranagar, Bengaluru",
        city="Bengaluru",
        diet="veg",
        allergens=[],
        default_budget_paise=50_000,
    )

    async def _noop_recall(_uid: str, _q: str) -> list[str]:
        return []

    async def _noop_remember(_uid: str, _msgs: list[dict[str, str]]) -> bool:
        return True

    raw = [
        ev
        async for ev in stream_chat_turn(
            user=user,
            bearer_token="tok",
            thread_id="thread-hinglish-offtopic",
            message="mujhe python script likh do",
            model=model,
            tools=[],
            checkpointer=InMemorySaver(),
            recall_fn=_noop_recall,
            remember_fn=_noop_remember,
        )
    ]
    events = _parse_sse(raw)
    assert model.calls == 0
    reply = "".join(data.get("delta", "") for name, data in events if name == "text")
    assert "sirf twiggy food ordering" in reply.lower()


async def test_hinglish_affirmation_still_interrupts_before_place_order() -> None:
    executed = False

    async def _fake_place(confirmation_id: str, ack_high_value: bool = False) -> str:
        nonlocal executed
        executed = True
        return json.dumps({"id": "ord-h1", "status": "PLACED"})

    tool = StructuredTool.from_function(
        coroutine=_fake_place,
        name="place_order",
        description="Place order",
        args_schema=_StubPlaceArgs,
    )
    user = User(
        id=uuid.uuid4(),
        name="Garv",
        address="4B, Indiranagar, Bengaluru",
        city="Bengaluru",
        diet="veg",
        allergens=["peanut"],
        default_budget_paise=50_000,
    )
    model = _StubModel()

    async def _noop_recall(_uid: str, _q: str) -> list[str]:
        return []

    async def _noop_remember(_uid: str, _msgs: list[dict[str, str]]) -> bool:
        return True

    raw = [
        ev
        async for ev in stream_chat_turn(
            user=user,
            bearer_token="tok",
            thread_id="thread-hinglish-confirm",
            message="Haan kar do order",
            model=model,
            tools=[tool],
            checkpointer=InMemorySaver(),
            recall_fn=_noop_recall,
            remember_fn=_noop_remember,
        )
    ]
    events = _parse_sse(raw)
    assert executed is False
    assert any(name == "preview" and data.get("approval_required") is True for name, data in events)
    assert events[-1] == (
        "done",
        {"thread_id": "thread-hinglish-confirm", "status": "awaiting_approval"},
    )


async def test_hinglish_incomplete_profile_returns_hinglish_notice() -> None:
    model = _ScriptedModel([])
    user = User(
        id=uuid.uuid4(),
        name="Garv",
        address=None,
        city="",
        diet="veg",
        allergens=[],
        default_budget_paise=50_000,
    )

    async def _noop_recall(_uid: str, _q: str) -> list[str]:
        return []

    async def _noop_remember(_uid: str, _msgs: list[dict[str, str]]) -> bool:
        return True

    raw = [
        ev
        async for ev in stream_chat_turn(
            user=user,
            bearer_token="tok",
            thread_id="thread-hinglish-profile",
            message="Mujhe kuch spicy khana hai",
            model=model,
            tools=[],
            checkpointer=InMemorySaver(),
            recall_fn=_noop_recall,
            remember_fn=_noop_remember,
        )
    ]
    events = _parse_sse(raw)
    assert model.calls == 0
    reply = "".join(data.get("delta", "") for name, data in events if name == "text")
    assert "profile complete" in reply.lower()
    assert "delivery address" in reply.lower()


async def test_language_switch_injects_per_turn_directive() -> None:
    captured_prompts: list[str] = []

    class _CaptureModel:
        def bind_tools(self, _tools: list[Any]) -> _CaptureModel:
            return self

        async def ainvoke(self, messages: list[Any]) -> AIMessage:
            captured_prompts.append(str(messages[0].content))
            return AIMessage(content="ok")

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

    async def _noop_recall(_uid: str, _q: str) -> list[str]:
        return []

    async def _noop_remember(_uid: str, _msgs: list[dict[str, str]]) -> bool:
        return True

    turns = [
        "Show me mild paneer dishes",
        "Ab kuch teekha batao 300 ke andar",
        "Actually reply in English, what is in my cart?",
    ]
    for msg in turns:
        _ = [
            ev
            async for ev in stream_chat_turn(
                user=user,
                bearer_token="tok",
                thread_id="thread-lang-switch",
                message=msg,
                model=model,
                tools=[],
                checkpointer=saver,
                recall_fn=_noop_recall,
                remember_fn=_noop_remember,
            )
        ]

    assert "Respond strictly in natural English." in captured_prompts[0]
    assert "Respond in natural, casual Roman-script Hinglish" in captured_prompts[1]
    assert "Respond strictly in natural English." in captured_prompts[2]


async def test_food_context_injected_into_system_prompt() -> None:
    from app.services.context_service import FoodContext, WeatherSnapshot

    captured_prompts: list[str] = []

    class _CaptureModel:
        def bind_tools(self, _tools: list[Any]) -> _CaptureModel:
            return self

        async def ainvoke(self, messages: list[Any]) -> AIMessage:
            captured_prompts.append(str(messages[0].content))
            return AIMessage(content="Hot chai and samosas are great for this rain!")

    async def _fake_context(_user: Any) -> FoodContext:
        return FoodContext(
            local_time="5:15 PM",
            timezone="Asia/Kolkata",
            meal_period="evening_snacks",
            meal_label="Evening Snacks",
            meal_hint="Suggest lighter bites and drinks.",
            weather=WeatherSnapshot(
                temp_c=22.0,
                feelslike_c=22.5,
                condition_text="Light rain",
                precip_mm=3.0,
                humidity=88,
                category="rainy",
                location_name="Bengaluru",
                food_hint="Warm comforting dishes and hot drinks.",
            ),
        )

    user = User(
        id=uuid.uuid4(),
        name="Garv",
        address="4B, Indiranagar, Bengaluru",
        city="Bengaluru",
        diet="veg",
        allergens=[],
        default_budget_paise=50_000,
    )

    async def _noop_recall(_uid: str, _q: str) -> list[str]:
        return []

    async def _noop_remember(_uid: str, _msgs: list[dict[str, str]]) -> bool:
        return True

    _ = [
        ev
        async for ev in stream_chat_turn(
            user=user,
            bearer_token="tok",
            thread_id="thread-context",
            message="What should I eat right now?",
            model=_CaptureModel(),
            tools=[],
            checkpointer=InMemorySaver(),
            recall_fn=_noop_recall,
            remember_fn=_noop_remember,
            context_fn=_fake_context,
        )
    ]
    assert "Evening Snacks" in captured_prompts[0]
    assert "Light rain" in captured_prompts[0]
    assert "Bengaluru" in captured_prompts[0]


async def test_clear_cart_interrupt_requires_matching_action_and_id() -> None:
    cleared = 0

    async def _fake_clear() -> str:
        nonlocal cleared
        cleared += 1
        return json.dumps({"cart_id": None, "item_count": 0, "reset_reason": "CLEARED"})

    class _ClearModel:
        def __init__(self) -> None:
            self.calls = 0

        def bind_tools(self, _tools: list[Any]) -> _ClearModel:
            return self

        async def ainvoke(self, _messages: list[Any]) -> AIMessage:
            self.calls += 1
            if self.calls == 1:
                return AIMessage(
                    content="",
                    tool_calls=[{"id": "call_clear_1", "name": "clear_cart", "args": {}}],
                )
            return AIMessage(content="Done.")

    tool = StructuredTool.from_function(
        coroutine=_fake_clear,
        name="clear_cart",
        description="Clear cart",
    )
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
    model = _ClearModel()

    async def _noop_recall(_uid: str, _q: str) -> list[str]:
        return []

    async def _noop_remember(_uid: str, _msgs: list[dict[str, str]]) -> bool:
        return True

    turn1 = _parse_sse(
        [
            ev
            async for ev in stream_chat_turn(
                user=user,
                bearer_token="tok",
                thread_id="thread-clear-ok",
                message="Clear my cart",
                model=model,
                tools=[tool],
                checkpointer=saver,
                recall_fn=_noop_recall,
                remember_fn=_noop_remember,
            )
        ]
    )
    assert cleared == 0
    preview_ev = next(
        data for name, data in turn1 if name == "preview" and data.get("approval_required")
    )
    assert preview_ev["payload"]["type"] == "clear_cart_approval"
    assert preview_ev["payload"]["action_id"] == "call_clear_1"

    # Matching action + action_id clears the cart exactly once.
    turn2 = _parse_sse(
        [
            ev
            async for ev in stream_chat_turn(
                user=user,
                bearer_token="tok",
                thread_id="thread-clear-ok",
                approve=True,
                pending_action="clear_cart",
                action_id="call_clear_1",
                model=model,
                tools=[tool],
                checkpointer=saver,
                recall_fn=_noop_recall,
                remember_fn=_noop_remember,
            )
        ]
    )
    assert cleared == 1
    assert any(name == "tool_result" and data["name"] == "clear_cart" for name, data in turn2)


async def test_clear_cart_never_triggered_by_unrelated_message_or_wrong_action() -> None:
    cleared = 0

    async def _fake_clear() -> str:
        nonlocal cleared
        cleared += 1
        return json.dumps({"cart_id": None, "item_count": 0, "reset_reason": "CLEARED"})

    class _ClearThenChatModel:
        def __init__(self) -> None:
            self.calls = 0

        def bind_tools(self, _tools: list[Any]) -> _ClearThenChatModel:
            return self

        async def ainvoke(self, _messages: list[Any]) -> AIMessage:
            self.calls += 1
            if self.calls == 1:
                return AIMessage(
                    content="",
                    tool_calls=[{"id": "call_clear_x", "name": "clear_cart", "args": {}}],
                )
            return AIMessage(content="Here are some masala dosa options!")

    tool = StructuredTool.from_function(
        coroutine=_fake_clear,
        name="clear_cart",
        description="Clear cart",
    )
    user = User(
        id=uuid.uuid4(),
        name="Garv",
        address="4B, Indiranagar, Bengaluru",
        city="Bengaluru",
        diet="veg",
        allergens=[],
        default_budget_paise=50_000,
    )

    async def _noop_recall(_uid: str, _q: str) -> list[str]:
        return []

    async def _noop_remember(_uid: str, _msgs: list[dict[str, str]]) -> bool:
        return True

    # Case 1: unrelated subsequent message supersedes the pending interrupt.
    saver1 = InMemorySaver()
    model1 = _ClearThenChatModel()
    _ = [
        ev
        async for ev in stream_chat_turn(
            user=user,
            bearer_token="tok",
            thread_id="thread-clear-superseded",
            message="Clear my cart",
            model=model1,
            tools=[tool],
            checkpointer=saver1,
            recall_fn=_noop_recall,
            remember_fn=_noop_remember,
        )
    ]
    _ = [
        ev
        async for ev in stream_chat_turn(
            user=user,
            bearer_token="tok",
            thread_id="thread-clear-superseded",
            message="Yes show me masala dosa",
            model=model1,
            tools=[tool],
            checkpointer=saver1,
            recall_fn=_noop_recall,
            remember_fn=_noop_remember,
        )
    ]
    assert cleared == 0

    # Case 2: mismatched pending_action / action_id does NOT clear cart.
    saver2 = InMemorySaver()
    model2 = _ClearThenChatModel()
    _ = [
        ev
        async for ev in stream_chat_turn(
            user=user,
            bearer_token="tok",
            thread_id="thread-clear-mismatch",
            message="Clear my cart",
            model=model2,
            tools=[tool],
            checkpointer=saver2,
            recall_fn=_noop_recall,
            remember_fn=_noop_remember,
        )
    ]
    res = _parse_sse(
        [
            ev
            async for ev in stream_chat_turn(
                user=user,
                bearer_token="tok",
                thread_id="thread-clear-mismatch",
                approve=True,
                pending_action="place_order",
                action_id="wrong-id",
                model=model2,
                tools=[tool],
                checkpointer=saver2,
                recall_fn=_noop_recall,
                remember_fn=_noop_remember,
            )
        ]
    )
    assert cleared == 0
    assert any(
        name == "tool_result" and data["result"].get("error", {}).get("code") == "USER_DECLINED"
        for name, data in res
    )


async def test_clear_cart_hashes_long_provider_call_id_for_validation() -> None:
    from app.agent.graph import _action_id_for_tool_call, _order_idempotency_key
    from app.schemas.chat import ChatRequest

    long_id = "call_123456__thought__" + ("A" * 260)
    action_id = _action_id_for_tool_call(long_id)
    assert len(action_id) <= 128
    assert action_id.startswith("act_")
    # Same input produces same deterministic action_id.
    assert action_id == _action_id_for_tool_call(long_id)
    # ChatRequest accepts the compact action_id cleanly.
    req = ChatRequest(
        thread_id="t1",
        approve=True,
        pending_action="clear_cart",
        action_id=action_id,
    )
    assert req.action_id == action_id

    # Order idempotency_key always fits orders.idempotency_key (String(80)).
    idem_key = _order_idempotency_key(str(uuid.uuid4()), str(uuid.uuid4()), long_id)
    assert len(idem_key) <= 80


def test_add_cart_args_allows_zero_only_for_set_mode() -> None:
    import pytest

    from app.agent.mcp_tools import _AddCartArgs

    remove = _AddCartArgs(dish_id="D001", qty=0, mode="set")
    assert remove.qty == 0 and remove.mode == "set"

    with pytest.raises(ValueError):
        _AddCartArgs(dish_id="D001", qty=0, mode="add")


async def test_clear_cart_long_gemini_call_id_round_trips_confirm() -> None:
    cleared = 0
    long_call_id = "call_999__thought__" + ("B" * 250)

    async def _fake_clear() -> str:
        nonlocal cleared
        cleared += 1
        return json.dumps({"cart_id": None, "item_count": 0, "reset_reason": "CLEARED"})

    class _LongIdClearModel:
        def __init__(self) -> None:
            self.calls = 0

        def bind_tools(self, _tools: list[Any]) -> _LongIdClearModel:
            return self

        async def ainvoke(self, _messages: list[Any]) -> AIMessage:
            self.calls += 1
            if self.calls == 1:
                return AIMessage(
                    content="",
                    tool_calls=[{"id": long_call_id, "name": "clear_cart", "args": {}}],
                )
            return AIMessage(content="Cart cleared.")

    tool = StructuredTool.from_function(
        coroutine=_fake_clear,
        name="clear_cart",
        description="Clear cart",
    )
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
    model = _LongIdClearModel()

    async def _noop_recall(_uid: str, _q: str) -> list[str]:
        return []

    async def _noop_remember(_uid: str, _msgs: list[dict[str, str]]) -> bool:
        return True

    turn1 = _parse_sse(
        [
            ev
            async for ev in stream_chat_turn(
                user=user,
                bearer_token="tok",
                thread_id="thread-clear-long",
                message="Remove everything from my cart",
                model=model,
                tools=[tool],
                checkpointer=saver,
                recall_fn=_noop_recall,
                remember_fn=_noop_remember,
            )
        ]
    )
    preview_ev = next(
        data for name, data in turn1 if name == "preview" and data.get("approval_required")
    )
    action_id = preview_ev["payload"]["action_id"]
    assert len(action_id) <= 128
    assert cleared == 0

    turn2 = _parse_sse(
        [
            ev
            async for ev in stream_chat_turn(
                user=user,
                bearer_token="tok",
                thread_id="thread-clear-long",
                approve=True,
                pending_action="clear_cart",
                action_id=action_id,
                model=model,
                tools=[tool],
                checkpointer=saver,
                recall_fn=_noop_recall,
                remember_fn=_noop_remember,
            )
        ]
    )
    assert cleared == 1
    assert any(name == "tool_result" and data["name"] == "clear_cart" for name, data in turn2)


async def test_search_restaurants_capped_per_turn() -> None:
    from app.agent.graph import MAX_SEARCH_CALLS_PER_TURN

    invocations = 0

    async def _fake_search(query: str = "") -> str:
        nonlocal invocations
        invocations += 1
        return json.dumps({"city": "Pune", "total": 0, "results": [], "query": query})

    class _LoopingSearchModel:
        def __init__(self) -> None:
            self.calls = 0

        def bind_tools(self, _tools: list[Any]) -> _LoopingSearchModel:
            return self

        async def ainvoke(self, _messages: list[Any]) -> AIMessage:
            self.calls += 1
            if self.calls <= MAX_SEARCH_CALLS_PER_TURN + 1:
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": f"call_search_{self.calls}",
                            "name": "search_restaurants",
                            "args": {"query": "paneer biryani"},
                        }
                    ],
                )
            return AIMessage(content="Paneer biryani is not available in Pune.")

    tool = StructuredTool.from_function(
        coroutine=_fake_search,
        name="search_restaurants",
        description="Search restaurants",
    )
    user = User(
        id=uuid.uuid4(),
        name="Garv",
        address="FC Road, Pune",
        city="Pune",
        diet="veg",
        allergens=[],
        default_budget_paise=50_000,
    )

    async def _noop_recall(_uid: str, _q: str) -> list[str]:
        return []

    async def _noop_remember(_uid: str, _msgs: list[dict[str, str]]) -> bool:
        return True

    events = _parse_sse(
        [
            ev
            async for ev in stream_chat_turn(
                user=user,
                bearer_token="tok",
                thread_id="thread-search-cap",
                message="order 10 paneer biryanis",
                model=_LoopingSearchModel(),
                tools=[tool],
                checkpointer=InMemorySaver(),
                recall_fn=_noop_recall,
                remember_fn=_noop_remember,
            )
        ]
    )
    assert invocations == MAX_SEARCH_CALLS_PER_TURN
    assert any(
        name == "tool_result"
        and data["name"] == "search_restaurants"
        and data["result"].get("error", {}).get("code") == "SEARCH_LIMIT_REACHED"
        for name, data in events
    )
