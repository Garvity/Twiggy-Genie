"""MCP tool: search_restaurants (read-only)."""

from __future__ import annotations

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

from app.mcp_server.runtime import run_for_current_user
from app.mcp_server.schemas import MCPSearchResponse, map_search
from app.schemas.common import rupees_to_paise
from app.schemas.restaurant import (
    DEFAULT_MAX_DISHES_PER_RESTAURANT,
    DEFAULT_SEARCH_LIMIT,
    MAX_DISHES_PER_RESTAURANT,
    MAX_SEARCH_LIMIT,
)
from app.services.restaurant_service import search_restaurants as svc_search_restaurants


def register_restaurant_tools(server: MCPServer) -> None:
    @server.tool(
        name="search_restaurants",
        description=(
            "Search restaurants and matching safe dishes using the authenticated user's diet "
            "and allergen profile. Prices are in INR. Closed restaurants are sorted last."
        ),
        annotations=ToolAnnotations(
            title="Search Restaurants",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
        ),
    )
    async def search_restaurants(
        city: str | None = None,
        query: str | None = None,
        cuisine: str | None = None,
        max_price_inr: float | None = None,
        min_rating: float | None = None,
        max_eta_minutes: int | None = None,
        min_spice: int | None = None,
        max_spice: int | None = None,
        veg_only: bool = False,
        jain_only: bool = False,
        open_only: bool = False,
        limit: int = DEFAULT_SEARCH_LIMIT,
        offset: int = 0,
        max_dishes_per_restaurant: int = DEFAULT_MAX_DISHES_PER_RESTAURANT,
    ) -> MCPSearchResponse:
        max_price_paise = rupees_to_paise(max_price_inr) if max_price_inr is not None else None
        capped_limit = max(1, min(limit, MAX_SEARCH_LIMIT))
        capped_offset = max(0, offset)
        capped_dish_cap = max(1, min(max_dishes_per_restaurant, MAX_DISHES_PER_RESTAURANT))
        resp = await run_for_current_user(
            "search_restaurants",
            lambda session, user: svc_search_restaurants(
                session,
                user,
                city=city,
                query=query,
                cuisine=cuisine,
                max_price_paise=max_price_paise,
                min_rating=min_rating,
                max_eta_minutes=max_eta_minutes,
                min_spice=min_spice,
                max_spice=max_spice,
                veg_only=veg_only,
                jain_only=jain_only,
                open_only=open_only,
                limit=capped_limit,
                offset=capped_offset,
                max_dishes_per_restaurant=capped_dish_cap,
            ),
        )
        return map_search(resp)
