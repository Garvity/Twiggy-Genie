"""Unit tests for the ambiguous-dish add gate."""

from __future__ import annotations

import json
import uuid

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import StructuredTool
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel

from app.agent.ambiguity import (
    collect_shown_dishes,
    find_ambiguous_dish_add,
    normalize_dish_name,
)
from app.agent.graph import stream_chat_turn
from app.models import User


def _search_payload(rows: list[tuple[str, str, float, str, str]]) -> dict:
    """rows: (restaurant_id, restaurant_name, rating, dish_id, dish_name)."""
    return {
        "city": "Bengaluru",
        "total": len(rows),
        "results": [
            {
                "restaurant": {
                    "id": rid,
                    "name": rname,
                    "city": "Bengaluru",
                    "cuisine": "South Indian",
                    "rating": rating,
                    "is_open": True,
                    "eta_minutes": 30,
                },
                "matching_dishes": [
                    {
                        "id": did,
                        "name": dname,
                        "restaurant_id": rid,
                        "price_inr": 120.0,
                        "available": True,
                    }
                ],
                "hidden_for_safety": 0,
                "matching_dishes_total": 1,
            }
            for rid, rname, rating, did, dname in rows
        ],
    }


def _tool_message(call_id: str, payload: dict) -> ToolMessage:
    return ToolMessage(
        content=json.dumps(payload),
        tool_call_id=call_id,
        name="search_restaurants",
    )


MULTI = [
    ("R001", "Dosa Junction", 4.6, "D0001", "Mysore Masala Dosa"),
    ("R002", "Udupi Palace", 4.2, "D0002", "Mysore Masala Dosa"),
]
SINGLE = [("R001", "Dosa Junction", 4.6, "D0001", "Mysore Masala Dosa")]


def _conversation(rows: list[tuple[str, str, float, str, str]], user_reply: str) -> list:
    return [
        HumanMessage(content="show me south indian"),
        AIMessage(
            content="",
            tool_calls=[{"id": "c1", "name": "search_restaurants", "args": {}}],
        ),
        _tool_message("c1", _search_payload(rows)),
        AIMessage(content="Here are some dosas."),
        HumanMessage(content=user_reply),
    ]


def test_normalize_dish_name_folds_case_and_punctuation() -> None:
    assert normalize_dish_name("  Mysore  Masala Dosa ") == "mysore masala dosa"
    assert normalize_dish_name("Mysore-Masala Dosa!") == "mysore masala dosa"


def test_collect_shown_dishes_indexes_name_to_restaurants() -> None:
    index = collect_shown_dishes(_conversation(MULTI, "add mysore masala dosa"))
    assert "mysore masala dosa" in index
    options = index["mysore masala dosa"]
    assert {option.restaurant_id for option in options.values()} == {"R001", "R002"}


def test_blocks_when_same_dish_comes_from_two_restaurants() -> None:
    messages = _conversation(MULTI, "add mysore masala dosa")
    details = find_ambiguous_dish_add(messages, dish_id="D0001")
    assert details is not None
    assert details["dish_name"] == "mysore masala dosa"
    assert len(details["options"]) == 2
    # Highest rated option is surfaced so Genie can suggest it.
    assert details["highest_rated_restaurant"] == "Dosa Junction"
    assert details["highest_rated_dish_id"] == "D0001"
    assert details["options"][0]["restaurant_rating"] == 4.6


def test_allows_when_every_match_is_from_one_restaurant() -> None:
    messages = _conversation(SINGLE, "add mysore masala dosa")
    assert find_ambiguous_dish_add(messages, dish_id="D0001") is None


def test_allows_when_the_user_names_the_restaurant() -> None:
    messages = _conversation(MULTI, "add mysore masala dosa from Udupi Palace")
    assert find_ambiguous_dish_add(messages, dish_id="D0002") is None


def test_allows_when_the_user_asks_for_the_highest_rated() -> None:
    messages = _conversation(MULTI, "add the highest rated mysore masala dosa")
    assert find_ambiguous_dish_add(messages, dish_id="D0001") is None
    # Still blocks the non-highest option, since that is not what was asked for.
    assert find_ambiguous_dish_add(messages, dish_id="D0002") is not None


def test_removal_is_never_treated_as_an_ambiguous_add() -> None:
    messages = _conversation(MULTI, "remove mysore masala dosa")
    assert find_ambiguous_dish_add(messages, dish_id="D0001", mode="set", qty=0) is None


def test_unknown_dish_id_is_not_blocked() -> None:
    messages = _conversation(MULTI, "add mysore masala dosa")
    assert find_ambiguous_dish_add(messages, dish_id="D9999") is None


def test_same_name_from_one_restaurant_with_variants_is_not_ambiguous() -> None:
    rows = [
        ("R001", "Dosa Junction", 4.6, "D0001", "Mysore Masala Dosa"),
        ("R001", "Dosa Junction", 4.6, "D0002", "Mysore Masala Dosa"),
    ]
    messages = _conversation(rows, "add mysore masala dosa")
    assert find_ambiguous_dish_add(messages, dish_id="D0001") is None


class _AddArgs(BaseModel):
    dish_id: str
    qty: int = 1
    mode: str = "add"


class _SearchStubArgs(BaseModel):
    pass


class _StubModel:
    """Searches, then asks to add one of the two dosas without disambiguating."""

    def __init__(self) -> None:
        self.calls = 0

    def bind_tools(self, _tools: list) -> _StubModel:
        return self

    async def ainvoke(self, messages: list) -> AIMessage:
        self.calls += 1
        if self.calls == 1:
            return AIMessage(
                content="",
                tool_calls=[{"id": "c1", "name": "search_restaurants", "args": {}}],
            )
        if self.calls == 2:
            return AIMessage(
                content="",
                tool_calls=[{"id": "c2", "name": "add_to_cart", "args": {"dish_id": "D0001"}}],
            )
        return AIMessage(content="Which restaurant should I add it from?")


async def test_graph_blocks_ambiguous_add_and_never_calls_the_tool() -> None:
    added: list[str] = []

    async def _add(dish_id: str, qty: int = 1, mode: str = "add") -> str:
        added.append(dish_id)
        return json.dumps({"item_count": 1})

    async def _search() -> str:
        return json.dumps(_search_payload(MULTI))

    add_tool = StructuredTool.from_function(
        coroutine=_add, name="add_to_cart", description="add", args_schema=_AddArgs
    )
    search_tool = StructuredTool.from_function(
        coroutine=_search,
        name="search_restaurants",
        description="search",
        args_schema=_SearchStubArgs,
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

    events = [
        ev
        async for ev in stream_chat_turn(
            user=user,
            bearer_token="tok",
            thread_id=f"thread-{uuid.uuid4()}",
            message="add mysore masala dosa",
            model=_StubModel(),
            tools=[search_tool, add_tool],
            checkpointer=InMemorySaver(),
            recall_fn=_noop_recall,
            remember_fn=_noop_remember,
        )
    ]

    assert added == [], "the ambiguous add must never reach the tool"
    payloads = []
    for chunk in events:
        for line in chunk.strip().splitlines():
            if line.startswith("data:"):
                data = json.loads(line[5:].strip())
                if "result" in data:
                    payloads.append(data["result"])
    ambiguous = [
        p for p in payloads if isinstance(p, dict) and "error" in p
    ]
    assert ambiguous, "expected an AMBIGUOUS_DISH_RESTAURANT tool error"
    err = ambiguous[0]["error"]
    assert err["code"] == "AMBIGUOUS_DISH_RESTAURANT"
    assert len(err["details"]["options"]) == 2
    assert err["details"]["highest_rated_restaurant"] == "Dosa Junction"


def _conversation_with_ask(rows, user_reply: str, ask_text: str) -> list:
    """Search results, then Genie's disambiguation question, then the user's pick."""
    return [
        HumanMessage(content="show me south indian"),
        AIMessage(content="", tool_calls=[{"id": "c1", "name": "search_restaurants", "args": {}}]),
        _tool_message("c1", _search_payload(rows)),
        AIMessage(content="Here are some dosas."),
        HumanMessage(content="add mysore masala dosa"),
        AIMessage(
            content="",
            tool_calls=[{"id": "c2", "name": "add_to_cart", "args": {"dish_id": "D0001"}}],
        ),
        ToolMessage(
            content=json.dumps(
                {"error": {"code": "AMBIGUOUS_DISH_RESTAURANT", "message": "Ask first."}}
            ),
            tool_call_id="c2",
            name="add_to_cart",
        ),
        AIMessage(content=ask_text),
        HumanMessage(content=user_reply),
    ]


ASK_TEXT = (
    "Mysore Masala Dosa is available at Udupi Palace (4.2★) and Dosa Junction (4.6★). "
    "Which one should I add? Dosa Junction is the highest rated."
)


def test_ordinal_reply_resolves_against_the_order_genie_listed() -> None:
    # Genie listed Udupi Palace first, so "1" means Udupi (D0002), not the rating order.
    messages = _conversation_with_ask(MULTI, "the first one", ASK_TEXT)
    assert find_ambiguous_dish_add(messages, dish_id="D0002") is None
    # Picking the other one is still ambiguous for this reply.
    assert find_ambiguous_dish_add(messages, dish_id="D0001") is not None


def test_labelled_and_bare_ordinals_both_resolve() -> None:
    for reply in ("option 2", "#2", "no. 2", "2", "second", "the second one"):
        messages = _conversation_with_ask(MULTI, reply, ASK_TEXT)
        assert find_ambiguous_dish_add(messages, dish_id="D0001") is None, reply


def test_quantity_style_messages_are_not_treated_as_ordinals() -> None:
    # "2" here is a quantity, not a choice, so the add must still be blocked.
    messages = _conversation_with_ask(MULTI, "add 2 plates of mysore masala dosa", ASK_TEXT)
    assert find_ambiguous_dish_add(messages, dish_id="D0001") is not None


def test_ordinal_falls_back_to_rating_order_without_a_prior_question() -> None:
    messages = _conversation(MULTI, "1")
    # Highest rated (D0001) is option 1 when Genie has not listed them yet.
    assert find_ambiguous_dish_add(messages, dish_id="D0001") is None
    assert find_ambiguous_dish_add(messages, dish_id="D0002") is not None


def test_ordinal_beyond_the_option_count_is_still_blocked() -> None:
    messages = _conversation_with_ask(MULTI, "option 7", ASK_TEXT)
    assert find_ambiguous_dish_add(messages, dish_id="D0001") is not None


# --- shortened restaurant names (e.g. "Tadka Cafe" for "Tadka Cafe 73") -------------

NUMBERED = [
    ("R073", "Tadka Cafe 73", 4.6, "D1815", "Kadai Paneer Regular"),
    ("R025", "Dosa Co 25", 3.6, "D9911", "Kadai Paneer Regular"),
]


def test_shortened_restaurant_name_resolves_and_is_not_blocked() -> None:
    """Typing "from Tadka Cafe" must match "Tadka Cafe 73" (no numeric suffix)."""
    messages = _conversation(NUMBERED, "Add Kadai Paneer from Tadka Cafe")
    assert find_ambiguous_dish_add(messages, dish_id="D1815") is None


def test_full_restaurant_name_still_resolves() -> None:
    messages = _conversation(NUMBERED, "Add Kadai Paneer from Tadka Cafe 73")
    assert find_ambiguous_dish_add(messages, dish_id="D1815") is None


def test_shortened_name_matches_the_right_restaurant_only() -> None:
    # Naming Dosa Co must resolve to Dosa Co's dish, not to Tadka Cafe's.
    messages = _conversation(NUMBERED, "add kadai paneer from Dosa Co")
    assert find_ambiguous_dish_add(messages, dish_id="D9911") is None
    assert find_ambiguous_dish_add(messages, dish_id="D1815") is not None


def test_no_restaurant_mentioned_is_still_blocked() -> None:
    messages = _conversation(NUMBERED, "add kadai paneer")
    assert find_ambiguous_dish_add(messages, dish_id="D1815") is not None


def test_shortened_name_matching_two_candidates_stays_ambiguous() -> None:
    """Two branches sharing the same words cannot be resolved by the short form."""
    rows = [
        ("R073", "Tadka Cafe 73", 4.6, "D1815", "Kadai Paneer Regular"),
        ("R074", "Tadka Cafe 74", 4.2, "D1816", "Kadai Paneer Regular"),
    ]
    messages = _conversation(rows, "add kadai paneer from Tadka Cafe")
    assert find_ambiguous_dish_add(messages, dish_id="D1815") is not None
    # The full branch name resolves again.
    messages_full = _conversation(rows, "add kadai paneer from Tadka Cafe 74")
    assert find_ambiguous_dish_add(messages_full, dish_id="D1816") is None
