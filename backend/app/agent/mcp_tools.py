"""Real Streamable HTTP MCP client converting the Twiggy /mcp tools into LangChain tools."""

from __future__ import annotations

import json
import time
import uuid
from typing import Any, Literal

import httpx
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field, model_validator

from app.core.config import settings
from app.core.telemetry import get_current_traceparent, get_request_telemetry, start_span
from app.schemas.restaurant import (
    DEFAULT_SEARCH_LIMIT,
    MAX_DISHES_PER_RESTAURANT,
    MAX_MENU_PAGE_SIZE,
    MAX_SEARCH_LIMIT,
)

# Genie shows 6 relevant dishes by default, so ask the service for 6 per restaurant.
AGENT_DEFAULT_DISHES_PER_RESTAURANT = 6


def _decode_mcp_response(resp: httpx.Response) -> dict[str, Any]:
    ctype = resp.headers.get("content-type", "")
    if "text/event-stream" in ctype:
        for line in resp.text.splitlines():
            if line.startswith("data:"):
                raw = line[5:].strip()
                if raw:
                    return json.loads(raw)  # type: ignore[no-any-return]
        raise ValueError(f"Empty SSE response from /mcp: {resp.text[:200]}")
    return resp.json()  # type: ignore[no-any-return]


async def call_mcp_tool(
    *,
    mcp_url: str,
    bearer_token: str,
    name: str,
    arguments: dict[str, Any],
    timeout: float = 30.0,
) -> str:
    """Execute one tool call against /mcp over Streamable HTTP with the user's bearer JWT."""
    headers = {
        "Authorization": f"Bearer {bearer_token}",
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }
    tp = get_current_traceparent()
    if tp:
        headers["traceparent"] = tp
    req_stats = get_request_telemetry()
    if req_stats is not None and req_stats.request_id:
        headers["X-Request-Id"] = req_stats.request_id
    payload = {
        "jsonrpc": "2.0",
        "id": uuid.uuid4().hex,
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    }
    started = time.perf_counter()
    with start_span(f"mcp.client.{name}", **{"mcp.tool.name": name}) as span:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(mcp_url, headers=headers, json=payload)
            span.set_attribute("http.response.status_code", resp.status_code)
            resp.raise_for_status()
            body = _decode_mcp_response(resp)
        elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
        span.set_attribute("mcp.client.elapsed_ms", elapsed_ms)

        result = body.get("result", {})
        if result.get("isError"):
            span.set_attribute("mcp.client.is_error", True)
            content = result.get("content") or []
            text = content[0].get("text", "") if content else ""
            # Strip mcp==2.4.0's "Error executing tool <name>: " prefix when JSON is present.
            json_start = text.find("{")
            if json_start != -1:
                return text[json_start:]
            return text or '{"error":{"code":"TOOL_ERROR"}}'
        span.set_attribute("mcp.client.is_error", False)
        if result.get("structuredContent") is not None:
            return json.dumps(result["structuredContent"])
        content = result.get("content") or []
        return content[0].get("text", "{}") if content else "{}"


class _SearchArgs(BaseModel):
    city: str | None = None
    query: str | None = None
    cuisine: str | None = None
    max_price_inr: float | None = None
    min_rating: float | None = None
    max_eta_minutes: int | None = None
    min_spice: int | None = None
    max_spice: int | None = None
    veg_only: bool = False
    jain_only: bool = False
    open_only: bool = False
    limit: int = Field(default=DEFAULT_SEARCH_LIMIT, ge=1, le=MAX_SEARCH_LIMIT)
    offset: int = Field(default=0, ge=0)
    max_dishes_per_restaurant: int = Field(
        default=AGENT_DEFAULT_DISHES_PER_RESTAURANT,
        ge=1,
        le=MAX_DISHES_PER_RESTAURANT,
    )


class _MenuArgs(BaseModel):
    restaurant_id: str
    include_unavailable: bool = False
    limit: int | None = Field(default=None, ge=1, le=MAX_MENU_PAGE_SIZE)
    offset: int = Field(default=0, ge=0)


class _AddCartArgs(BaseModel):
    dish_id: str
    qty: int = Field(default=1, ge=0)
    mode: Literal["add", "set"] = "add"
    replace_cart: bool = False

    @model_validator(mode="after")
    def _validate_qty_for_mode(self) -> _AddCartArgs:
        if self.mode == "add" and self.qty < 1:
            raise ValueError("qty must be >= 1 when mode='add'.")
        return self


class _EmptyArgs(BaseModel):
    pass


class _PlaceOrderArgs(BaseModel):
    confirmation_id: str
    ack_high_value: bool = False
    idempotency_key: str | None = None


class _OrderIdArgs(BaseModel):
    order_id: str


def build_mcp_tools(
    bearer_token: str,
    *,
    mcp_url: str | None = None,
) -> list[StructuredTool]:
    """Bind the Twiggy /mcp tools as LangChain StructuredTools for one user turn."""
    target_url = (mcp_url or settings.effective_mcp_url).rstrip("/")

    def _make_coro(tool_name: str) -> Any:
        async def _run(**kwargs: Any) -> str:
            cleaned = {k: v for k, v in kwargs.items() if v is not None}
            return await call_mcp_tool(
                mcp_url=target_url,
                bearer_token=bearer_token,
                name=tool_name,
                arguments=cleaned,
            )

        return _run

    return [
        StructuredTool.from_function(
            coroutine=_make_coro("search_restaurants"),
            name="search_restaurants",
            description=(
                "Search restaurants and matching safe dishes using the user's diet and allergens. "
                "Prices are in INR. Closed restaurants appear last. Supports offset/limit "
                "pagination over restaurants (limit up to 120) and max_dishes_per_restaurant "
                "per restaurant (default 6). Responses include total, has_more and next_offset."
            ),
            args_schema=_SearchArgs,
        ),
        StructuredTool.from_function(
            coroutine=_make_coro("get_menu"),
            name="get_menu",
            description=(
                "Return the safety-filtered menu for one restaurant id (e.g. R001). Omit "
                "limit for the full menu; pass limit/offset to page through large menus."
            ),
            args_schema=_MenuArgs,
        ),
        StructuredTool.from_function(
            coroutine=_make_coro("add_to_cart"),
            name="add_to_cart",
            description=(
                "Add (mode='add') or set exact quantity (mode='set') for a dish id in the cart. "
                "Use mode='set' with qty=0 to remove one specific dish without clearing the cart."
            ),
            args_schema=_AddCartArgs,
        ),
        StructuredTool.from_function(
            coroutine=_make_coro("view_cart"),
            name="view_cart",
            description="Show the user's active cart lines, INR totals, ETA, and warnings.",
            args_schema=_EmptyArgs,
        ),
        StructuredTool.from_function(
            coroutine=_make_coro("clear_cart"),
            name="clear_cart",
            description=(
                "Empty the ENTIRE active cart at once. ONLY use when the user explicitly asks "
                "to clear/empty everything or start over — NEVER use to remove one or specific "
                "items (use add_to_cart with mode='set', qty=0 for specific dishes). "
                "Requires explicit user confirmation."
            ),
            args_schema=_EmptyArgs,
        ),
        StructuredTool.from_function(
            coroutine=_make_coro("preview_order"),
            name="preview_order",
            description=(
                "Validate the cart and return a summary plus a single-use confirmation_id."
            ),
            args_schema=_EmptyArgs,
        ),
        StructuredTool.from_function(
            coroutine=_make_coro("place_order"),
            name="place_order",
            description=(
                "Place the order using a valid confirmation_id from preview_order. "
                "Orders above INR 2,000 require ack_high_value=true."
            ),
            args_schema=_PlaceOrderArgs,
        ),
        StructuredTool.from_function(
            coroutine=_make_coro("track_order"),
            name="track_order",
            description="Get the current simulated status, ETA, and events for an order id.",
            args_schema=_OrderIdArgs,
        ),
        StructuredTool.from_function(
            coroutine=_make_coro("cancel_order"),
            name="cancel_order",
            description="Cancel an order if it is still PLACED, ACCEPTED, or PREPARING.",
            args_schema=_OrderIdArgs,
        ),
    ]
