"""Integration tests verifying the MCP server end-to-end against PostgreSQL."""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult
from sqlalchemy.ext.asyncio import AsyncSession

from app.mcp_server.server import EXPECTED_TOOL_NAMES, mcp_server
from scripts.seed import seed_all
from tests.integration.helpers import create_test_user_and_token


async def _call(name: str, args: dict[str, Any]) -> CallToolResult:
    result = await mcp_server.call_tool(name, args)
    assert isinstance(result, CallToolResult)
    return result


async def test_mcp_tools_end_to_end_order_flow(db_session: AsyncSession) -> None:
    await seed_all(db_session)
    token, user = await create_test_user_and_token(
        db_session,
        diet="veg",
        allergens=["peanut"],
        city="Bengaluru",
        budget=500,
        token_kind="mcp",
    )

    tools = await mcp_server.list_tools()
    assert {t.name for t in tools} == EXPECTED_TOOL_NAMES

    access = AccessToken(
        token=token,
        client_id=str(user.id),
        scopes=["mcp"],
        subject=str(user.id),
    )
    ctx_token = auth_context_var.set(AuthenticatedUser(access))
    try:
        search_res = await _call("search_restaurants", {"max_price_inr": 350, "limit": 5})
        assert not search_res.is_error

        menu_res = await _call("get_menu", {"restaurant_id": "R001"})
        assert not menu_res.is_error

        add_res = await _call("add_to_cart", {"dish_id": "D0001", "qty": 1})
        assert not add_res.is_error

        # Place without valid confirmation id must fail with structured error.
        # mcp>=2.0 raises ToolError for in-process call_tool(); HTTP serializes isError=true.
        with pytest.raises(ToolError) as exc_info:
            await _call("place_order", {"confirmation_id": str(uuid.uuid4())})
        raw_err = str(exc_info.value)
        err_payload = json.loads(raw_err[raw_err.find("{") :] if "{" in raw_err else raw_err)
        assert err_payload["error"]["code"] == "CONFIRMATION_INVALID"

        preview_res = await _call("preview_order", {})
        assert not preview_res.is_error
        assert preview_res.structured_content is not None
        conf_id = str(preview_res.structured_content["confirmation_id"])

        place_res = await _call("place_order", {"confirmation_id": conf_id})
        assert not place_res.is_error
        assert place_res.structured_content is not None
        order_id = str(place_res.structured_content["id"])

        track_res = await _call("track_order", {"order_id": order_id})
        assert not track_res.is_error

        cancel_res = await _call("cancel_order", {"order_id": order_id})
        assert not cancel_res.is_error
    finally:
        auth_context_var.reset(ctx_token)
