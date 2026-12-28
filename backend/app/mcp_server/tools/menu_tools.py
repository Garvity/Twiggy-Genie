"""MCP tool: get_menu (read-only)."""

from __future__ import annotations

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

from app.mcp_server.runtime import run_for_current_user
from app.mcp_server.schemas import MCPMenuResponse, map_menu
from app.schemas.restaurant import MAX_MENU_PAGE_SIZE
from app.services.menu_service import get_restaurant_menu


def register_menu_tools(server: MCPServer) -> None:
    @server.tool(
        name="get_menu",
        description=(
            "Return the menu for one restaurant id (for example R001). Dishes that conflict "
            "with the user's diet or allergens are filtered out and counted in hidden_for_safety."
        ),
        annotations=ToolAnnotations(
            title="Get Restaurant Menu",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
        ),
    )
    async def get_menu(
        restaurant_id: str,
        include_unavailable: bool = False,
        limit: int | None = None,
        offset: int = 0,
    ) -> MCPMenuResponse:
        capped_limit = None if limit is None else max(1, min(limit, MAX_MENU_PAGE_SIZE))
        menu = await run_for_current_user(
            "get_menu",
            lambda session, user: get_restaurant_menu(
                session,
                user,
                restaurant_id,
                include_unavailable=include_unavailable,
                limit=capped_limit,
                offset=max(0, offset),
            ),
        )
        return map_menu(menu)
