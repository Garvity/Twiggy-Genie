"""Bounded conversation context for the LangGraph agent.

The checkpointer keeps the full message history in Postgres (that is the source of
truth for the thread and for frontend replay). What the model *sees* each turn is
compacted here so old tool payloads cannot grow the prompt without bound.

Compaction never changes message ordering or the tool-call/tool-result pairing:
messages are only dropped from the front at a human-message boundary, and tool
results are replaced with a smaller, still-JSON payload that keeps the identifiers
needed for follow-up cart actions, confirmations, and safety errors.
"""

from __future__ import annotations

import json
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

# Keep roughly the last dozen exchanges, and the last few messages verbatim.
DEFAULT_MAX_CONTEXT_MESSAGES = 24
DEFAULT_RECENT_FULL_MESSAGES = 8
# Large enough that a compacted search result still lists ~10 restaurants (a
# typical city search) so a repeated dish stays disambiguable after compaction,
# while staying well below the raw payload size.
DEFAULT_TOOL_RESULT_CHARS = 4000

# Scalar fields that stay in a compacted tool result.
_SCALAR_KEEP = (
    "id",
    "cart_id",
    "restaurant_id",
    "restaurant_name",
    "restaurant_is_open",
    "confirmation_id",
    "status",
    "total",
    "total_inr",
    "subtotal_inr",
    "total_paise",
    "item_count",
    "has_more",
    "next_offset",
    "offset",
    "matching_dishes_total",
    "hidden_for_safety",
    "requires_ack",
    "requires_high_value_ack",
    "exceeds_budget",
    "expires_at",
    "eta_minutes",
    "warnings",
    "reset_reason",
    "existing_items_note",
    "message",
)

# List fields that are trimmed to a few representative entries.
_LIST_KEEP = ("results", "dishes", "items", "matching_dishes")

# Fields kept per trimmed list entry.
_ITEM_KEEP = (
    "id",
    "dish_id",
    "restaurant_id",
    "restaurant_name",
    "name",
    "qty",
    "available",
    "price_inr",
    "price_paise",
    "unit_price_inr",
    "line_total_inr",
    "is_open",
    "eta_minutes",
    "city",
    "cuisine",
)

_MAX_ITEMS_PER_LIST = 12

# Dishes kept per restaurant inside one search result.
_MAX_DISHES_PER_RESULT = 5


def _trim_item(item: Any) -> Any:
    if not isinstance(item, dict):
        return item if isinstance(item, (str, int, float, bool)) else None
    trimmed: dict[str, Any] = {}
    for key in _ITEM_KEEP:
        if key in item:
            value = item[key]
            if isinstance(value, (str, int, float, bool)) or value is None:
                trimmed[key] = value
    # A search result nests its restaurant and matching dishes inside the entry.
    nested = item.get("restaurant")
    if isinstance(nested, dict):
        trimmed["restaurant"] = {
            k: nested[k]
            for k in ("id", "name", "city", "cuisine", "is_open", "eta_minutes")
            if k in nested and isinstance(nested[k], (str, int, float, bool))
        }
    nested_dishes = item.get("matching_dishes")
    if isinstance(nested_dishes, list):
        trimmed["matching_dishes"] = [
            _trim_item(dish) for dish in nested_dishes[:_MAX_DISHES_PER_RESULT]
        ]
        if len(nested_dishes) > _MAX_DISHES_PER_RESULT:
            trimmed["matching_dishes_truncated"] = (
                len(nested_dishes) - _MAX_DISHES_PER_RESULT
            )
    for key in ("hidden_for_safety", "matching_dishes_total"):
        if isinstance(item.get(key), int):
            trimmed[key] = item[key]
    return trimmed


def _trim_deepest_dish_list(compact: dict[str, Any]) -> bool:
    """Drop one dish from the longest nested `matching_dishes` list.

    Keeping dish depth even across results means the budget is spent on breadth
    (more restaurants visible) before depth — which is what "which restaurant did
    you mean?" needs.
    """
    deepest: dict[str, Any] | None = None
    deepest_len = 1
    for key in _LIST_KEEP:
        entries = compact.get(key)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            dishes = entry.get("matching_dishes")
            if isinstance(dishes, list) and len(dishes) > deepest_len:
                deepest = entry
                deepest_len = len(dishes)
    if deepest is None:
        return False
    dishes = deepest["matching_dishes"]
    deepest["matching_dishes"] = dishes[:-1]
    deepest["matching_dishes_truncated"] = int(
        deepest.get("matching_dishes_truncated", 0)
    ) + 1
    return True


def _drop_last_result(compact: dict[str, Any]) -> bool:
    """Drop the last entry of any top-level result list that still has more than one."""
    for key in _LIST_KEEP:
        entries = compact.get(key)
        if isinstance(entries, list) and len(entries) > 1:
            compact[key] = entries[:-1]
            compact[f"{key}_truncated"] = int(compact.get(f"{key}_truncated", 0)) + 1
            return True
    return False


def compact_tool_payload(parsed: Any, *, char_limit: int = DEFAULT_TOOL_RESULT_CHARS) -> Any:
    """Shrink a parsed tool result while keeping the fields later reasoning depends on."""
    if isinstance(parsed, dict) and "error" in parsed and isinstance(parsed.get("error"), dict):
        err = parsed["error"]
        return {
            "error": {
                "code": err.get("code"),
                "message": err.get("message"),
                "details": err.get("details") or {},
            }
        }
    if not isinstance(parsed, dict):
        text = json.dumps(parsed, default=str)
        return parsed if len(text) <= char_limit else {"truncated": text[: char_limit]}

    compact: dict[str, Any] = {
        key: parsed[key]
        for key in _SCALAR_KEEP
        if key in parsed and not isinstance(parsed[key], (dict, list))
    }
    for key in _LIST_KEEP:
        raw_list = parsed.get(key)
        if isinstance(raw_list, list):
            compact[key] = [_trim_item(entry) for entry in raw_list[:_MAX_ITEMS_PER_LIST]]
            if len(raw_list) > _MAX_ITEMS_PER_LIST:
                compact[f"{key}_truncated"] = len(raw_list) - _MAX_ITEMS_PER_LIST

    # Trim dish depth first so every restaurant stays visible, then drop results.
    while len(json.dumps(compact, default=str)) > char_limit:
        if _trim_deepest_dish_list(compact):
            continue
        if _drop_last_result(compact):
            continue
        return {
            "truncated": True,
            "keys": sorted(str(k) for k in parsed),
            "original_chars": len(json.dumps(parsed, default=str)),
        }
    return compact


def compact_tool_message(
    message: ToolMessage,
    *,
    char_limit: int = DEFAULT_TOOL_RESULT_CHARS,
) -> ToolMessage:
    """Return a copy of a tool message with a bounded, still-valid JSON payload."""
    raw = message.content if isinstance(message.content, str) else json.dumps(message.content)
    if len(raw) <= char_limit:
        return message
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return message.model_copy(update={"content": raw[:char_limit]})
    compacted = compact_tool_payload(parsed, char_limit=char_limit)
    return message.model_copy(update={"content": json.dumps(compacted, default=str)})


def _cut_index(messages: list[BaseMessage], max_messages: int) -> int:
    """Return the first index to keep, never splitting a tool-call/result group."""
    if len(messages) <= max_messages:
        return 0
    earliest = len(messages) - max_messages
    for idx in range(earliest, len(messages)):
        if isinstance(messages[idx], HumanMessage):
            return idx
    return earliest


def compact_messages(
    messages: list[BaseMessage],
    *,
    max_messages: int = DEFAULT_MAX_CONTEXT_MESSAGES,
    recent_full: int = DEFAULT_RECENT_FULL_MESSAGES,
    tool_result_chars: int = DEFAULT_TOOL_RESULT_CHARS,
) -> list[BaseMessage]:
    """Bound history for one LLM call: drop old turns, compact old tool payloads."""
    if not messages:
        return []

    start = _cut_index(messages, max_messages)
    bounded = list(messages[start:])
    if len(bounded) <= recent_full:
        return bounded

    full_from = len(bounded) - recent_full
    out: list[BaseMessage] = []
    for idx, message in enumerate(bounded):
        if idx < full_from and isinstance(message, ToolMessage):
            out.append(compact_tool_message(message, char_limit=tool_result_chars))
        else:
            out.append(message)
    return out


def tool_call_pairing_is_valid(messages: list[BaseMessage]) -> bool:
    """True when every ToolMessage is preceded by an AIMessage with matching tool_calls."""
    pending: set[str] = set()
    for message in messages:
        if isinstance(message, AIMessage):
            pending = {str(tc.get("id")) for tc in (message.tool_calls or [])}
        elif isinstance(message, ToolMessage):
            if str(message.tool_call_id) not in pending:
                return False
            pending.discard(str(message.tool_call_id))
    return True
