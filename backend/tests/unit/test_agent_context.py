"""Unit tests for bounded agent context and tool-result compaction."""

from __future__ import annotations

import json

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

from app.agent.context import (
    compact_messages,
    compact_tool_payload,
    tool_call_pairing_is_valid,
)


def _tool_turn(call_id: str, payload: dict) -> list[BaseMessage]:
    return [
        AIMessage(
            content="",
            tool_calls=[{"id": call_id, "name": "search_restaurants", "args": {}}],
        ),
        ToolMessage(
            content=json.dumps(payload),
            tool_call_id=call_id,
            name="search_restaurants",
        ),
    ]


def _tool_content(message: ToolMessage) -> str:
    """ToolMessage.content is str | list; tests always write a JSON string."""
    content = message.content
    return content if isinstance(content, str) else json.dumps(content)


def _search_payload(count: int) -> dict:
    return {
        "city": "Bengaluru",
        "total": count,
        "has_more": True,
        "next_offset": count,
        "results": [
            {
                "restaurant": {
                    "id": f"R{idx:03d}",
                    "name": f"Kitchen {idx}",
                    "city": "Bengaluru",
                    "cuisine": "Indian",
                    "rating": 4.2,
                    "is_open": True,
                    "eta_minutes": 30,
                },
                "matching_dishes": [
                    {
                        "id": f"D{idx:04d}",
                        "name": f"Dish {idx}",
                        "restaurant_id": f"R{idx:03d}",
                        "price_inr": 220.0,
                        "available": True,
                        "allergens": ["dairy"],
                        "description": "x" * 500,
                    }
                ],
                "hidden_for_safety": 2,
                "matching_dishes_total": 9,
            }
            for idx in range(count)
        ],
    }


def test_recent_messages_are_kept_verbatim() -> None:
    messages: list[BaseMessage] = [HumanMessage(content="hi")]
    messages += _tool_turn("c1", _search_payload(12))
    messages.append(AIMessage(content="Here are 6 dishes."))

    bounded = compact_messages(messages, max_messages=24, recent_full=8)
    assert bounded == messages
    assert tool_call_pairing_is_valid(bounded)


def test_old_tool_results_are_compacted_but_keep_identifiers() -> None:
    messages: list[BaseMessage] = []
    for idx in range(6):
        messages.append(HumanMessage(content=f"turn {idx}"))
        messages += _tool_turn(f"c{idx}", _search_payload(12))

    bounded = compact_messages(messages, max_messages=24, recent_full=4)
    assert len(bounded) <= 24

    compacted = [m for m in bounded if isinstance(m, ToolMessage)]
    assert compacted, "expected tool results to survive compaction"

    # Old payloads shrink dramatically but still carry usable ids and pagination.
    old_content = _tool_content(compacted[0])
    old = json.loads(old_content)
    assert len(old_content) < len(json.dumps(_search_payload(12)))
    assert old["has_more"] is True
    assert old["next_offset"] == 12
    first_result = old["results"][0]
    assert first_result["restaurant"]["id"] == "R000"
    assert first_result["matching_dishes"][0]["id"] == "D0000"


def test_compaction_preserves_message_order_and_tool_call_pairing() -> None:
    messages: list[BaseMessage] = []
    for idx in range(8):
        messages.append(HumanMessage(content=f"turn {idx}"))
        messages += _tool_turn(f"c{idx}", _search_payload(4))

    bounded = compact_messages(messages, max_messages=10, recent_full=2)

    assert bounded[0].__class__ is HumanMessage
    assert tool_call_pairing_is_valid(bounded)
    human_turns = [m.content for m in bounded if isinstance(m, HumanMessage)]
    assert human_turns == sorted(human_turns, key=lambda c: int(str(c).split()[-1]))


def test_old_error_payloads_keep_their_code() -> None:
    payload = {
        "error": {
            "code": "QTY_LIMIT_EXCEEDED",
            "message": "Maximum quantity per item is 15.",
            "details": {"line_qty": 25, "max_qty_per_line": 15},
        }
    }
    compacted = compact_tool_payload(payload)
    assert compacted["error"]["code"] == "QTY_LIMIT_EXCEEDED"
    assert compacted["error"]["details"]["max_qty_per_line"] == 15


def test_compaction_drops_oversized_payload_down_to_a_valid_json_object() -> None:
    payload = _search_payload(40)
    compacted = compact_tool_payload(payload, char_limit=200)
    text = json.dumps(compacted)
    assert len(text) <= 400
    json.loads(text)  # still parseable by the model


def test_compaction_keeps_confirmation_and_cart_fields() -> None:
    payload = {
        "confirmation_id": "conf-1",
        "cart_id": "cart-1",
        "restaurant_id": "R001",
        "total_inr": 2500.0,
        "requires_ack": True,
        "expires_at": "2030-01-01T00:00:00Z",
        "items": [{"dish_id": "D0001", "qty": 10, "name": "Paneer Biryani"}] * 30,
    }
    compacted = compact_tool_payload(payload)
    assert compacted["confirmation_id"] == "conf-1"
    assert compacted["requires_ack"] is True
    assert compacted["total_inr"] == 2500.0
    assert compacted["expires_at"] == "2030-01-01T00:00:00Z"
    assert len(compacted["items"]) <= 12


def test_system_messages_are_not_part_of_bounded_history() -> None:
    messages: list[BaseMessage] = [
        SystemMessage(content="unused"),
        HumanMessage(content="hi"),
    ]
    bounded = compact_messages([messages[1]], max_messages=1)
    assert len(bounded) == 1
    assert bounded[0].content == "hi"


def _chilli_paneer_payload(restaurant_count: int) -> dict:
    """A 'chinese' search where the SAME dish appears at many restaurants."""
    return {
        "city": "Bengaluru",
        "total": restaurant_count,
        "has_more": restaurant_count > 12,
        "next_offset": restaurant_count if restaurant_count > 12 else None,
        "results": [
            {
                "restaurant": {
                    "id": f"R{idx:03d}",
                    "name": f"Wok House {idx}",
                    "city": "Bengaluru",
                    "cuisine": "Chinese",
                    "rating": 4.0 + idx / 100,
                    "is_open": True,
                    "eta_minutes": 30,
                },
                "matching_dishes": [
                    {
                        "id": f"D{idx:04d}",
                        "name": "Chilli Paneer",
                        "restaurant_id": f"R{idx:03d}",
                        "price_inr": 220.0,
                        "available": True,
                    }
                ],
                "hidden_for_safety": 0,
                "matching_dishes_total": 1,
            }
            for idx in range(restaurant_count)
        ],
    }


def test_compacted_search_keeps_every_restaurant_that_offered_a_repeated_dish() -> None:
    """Ambiguous-dish disambiguation must survive compaction of older turns."""
    messages: list[BaseMessage] = [HumanMessage(content="show me chinese")]
    messages += _tool_turn("c1", _chilli_paneer_payload(8))
    # Push the search far enough back that it is compacted, not sent verbatim.
    for idx in range(6):
        messages.append(HumanMessage(content=f"follow up {idx}"))
        messages.append(AIMessage(content="sure"))
    messages.append(HumanMessage(content="add chilli paneer"))

    bounded = compact_messages(messages, max_messages=24, recent_full=4)
    tool_messages = [m for m in bounded if isinstance(m, ToolMessage)]
    assert tool_messages, "expected the search result to survive compaction"

    payload = json.loads(_tool_content(tool_messages[0]))
    assert len(payload["results"]) == 8
    assert payload["total"] == 8
    names = {item["restaurant"]["name"] for item in payload["results"]}
    assert names == {f"Wok House {idx}" for idx in range(8)}
    assert all(
        item["matching_dishes"][0]["name"] == "Chilli Paneer"
        for item in payload["results"]
    )
    # Compacted content is never larger than the payload it replaces.
    assert len(_tool_content(tool_messages[0])) <= len(json.dumps(_chilli_paneer_payload(8)))


def test_compaction_still_caps_a_very_long_result_list() -> None:
    payload = _chilli_paneer_payload(40)
    compacted = compact_tool_payload(payload)
    assert len(compacted["results"]) <= 12
    assert compacted["results_truncated"] >= 1
    assert compacted["total"] == 40


def test_compaction_spends_the_budget_on_restaurant_breadth_before_dish_depth() -> None:
    """A 5-dish-per-restaurant search must still keep every restaurant visible."""
    payload = _chilli_paneer_payload(10)
    for idx, item in enumerate(payload["results"]):
        item["matching_dishes"] = [
            {
                "id": f"D{idx:04d}{j}",
                "name": f"Chinese Dish {j}",
                "restaurant_id": f"R{idx:03d}",
                "price_inr": 220.0,
                "available": True,
            }
            for j in range(5)
        ]

    compacted = compact_tool_payload(payload)
    assert len(compacted["results"]) == 10, "all restaurants must survive"
    assert all(item["matching_dishes"] for item in compacted["results"])
    assert any(
        item.get("matching_dishes_truncated", 0) > 0 for item in compacted["results"]
    )
    assert len(json.dumps(compacted)) <= 4000
