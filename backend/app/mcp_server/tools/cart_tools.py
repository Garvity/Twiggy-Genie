"""MCP tools: add_to_cart (writes), view_cart (read-only), and clear_cart (writes)."""

from __future__ import annotations

from typing import Literal

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

from app.mcp_server.runtime import run_for_current_user
from app.mcp_server.schemas import MCPCartResponse, map_cart
from app.services.cart_service import add_or_set_cart_item
from app.services.cart_service import clear_cart as svc_clear_cart
from app.services.cart_service import view_cart as svc_view_cart


def register_cart_tools(server: MCPServer) -> None:
    @server.tool(
        name="add_to_cart",
        description=(
            "Add (mode='add') or set exact quantity (mode='set') for a dish id in the user's "
            "active cart. Passing mode='set' with qty=0 removes the line. Enforces allergen, "
            "diet, closed-restaurant, availability, single-restaurant, staleness, and qty rules."
        ),
        annotations=ToolAnnotations(
            title="Add to Cart",
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=False,
        ),
    )
    async def add_to_cart(
        dish_id: str,
        qty: int = 1,
        mode: Literal["add", "set"] = "add",
        replace_cart: bool = False,
    ) -> MCPCartResponse:
        cart = await run_for_current_user(
            "add_to_cart",
            lambda session, user: add_or_set_cart_item(
                session,
                user,
                dish_id=dish_id,
                qty=qty,
                mode=mode,
                replace_cart=replace_cart,
            ),
        )
        return map_cart(cart)

    @server.tool(
        name="view_cart",
        description=(
            "Show the authenticated user's active cart lines, INR totals, ETA, and warnings."
        ),
        annotations=ToolAnnotations(
            title="View Cart",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
        ),
    )
    async def view_cart() -> MCPCartResponse:
        cart = await run_for_current_user(
            "view_cart",
            lambda session, user: svc_view_cart(session, user),
        )
        return map_cart(cart)

    @server.tool(
        name="clear_cart",
        description=(
            "Remove all items from the authenticated user's active cart (idempotent). "
            "Requires explicit user confirmation before calling."
        ),
        annotations=ToolAnnotations(
            title="Clear Cart",
            read_only_hint=False,
            destructive_hint=True,
            idempotent_hint=True,
        ),
    )
    async def clear_cart() -> MCPCartResponse:
        cart = await run_for_current_user(
            "clear_cart",
            lambda session, user: svc_clear_cart(session, user),
        )
        return map_cart(cart)
