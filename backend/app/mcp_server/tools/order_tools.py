"""MCP tools: preview_order, place_order, track_order, and cancel_order."""

from __future__ import annotations

import uuid

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

from app.guardrails import ErrorCode
from app.mcp_server.runtime import _tool_error, run_for_current_user
from app.mcp_server.schemas import (
    MCPCancelOrderResponse,
    MCPOrderPreviewResponse,
    MCPOrderResponse,
    map_cancel,
    map_order,
    map_preview,
)
from app.services.confirmation_service import create_order_preview
from app.services.order_service import cancel_order as svc_cancel_order
from app.services.order_service import get_order as svc_get_order
from app.services.order_service import place_order as svc_place_order


def _parse_uuid(raw: str, field_name: str) -> uuid.UUID:
    try:
        return uuid.UUID(raw.strip())
    except (ValueError, AttributeError) as exc:
        raise _tool_error(
            ErrorCode.CONFIRMATION_INVALID.value
            if field_name == "confirmation_id"
            else ErrorCode.NOT_FOUND.value,
            f"Invalid {field_name}: '{raw}'.",
        ) from exc


def register_order_tools(server: MCPServer) -> None:
    @server.tool(
        name="preview_order",
        description=(
            "Validate the active cart, summarise totals in INR and ETA, and return a "
            "single-use expiring confirmation_id required by place_order."
        ),
        annotations=ToolAnnotations(
            title="Preview Order",
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=False,
        ),
    )
    async def preview_order() -> MCPOrderPreviewResponse:
        preview = await run_for_current_user(
            "preview_order",
            lambda session, user: create_order_preview(session, user),
        )
        return map_preview(preview)

    @server.tool(
        name="place_order",
        description=(
            "Place an order. ALWAYS requires a valid, unexpired confirmation_id returned by "
            "preview_order. Orders above INR 2,000 require ack_high_value=true."
        ),
        annotations=ToolAnnotations(
            title="Place Order",
            read_only_hint=False,
            destructive_hint=True,
            idempotent_hint=False,
        ),
    )
    async def place_order(
        confirmation_id: str,
        ack_high_value: bool = False,
        idempotency_key: str | None = None,
    ) -> MCPOrderResponse:
        conf_uuid = _parse_uuid(confirmation_id, "confirmation_id")
        order = await run_for_current_user(
            "place_order",
            lambda session, user: svc_place_order(
                session,
                user,
                confirmation_id=conf_uuid,
                ack_high_value=ack_high_value,
                idempotency_key=idempotency_key,
            ),
        )
        return map_order(order)

    @server.tool(
        name="track_order",
        description="Get the current simulated lifecycle status, ETA, and events for an order id.",
        annotations=ToolAnnotations(
            title="Track Order",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
        ),
    )
    async def track_order(order_id: str) -> MCPOrderResponse:
        order_uuid = _parse_uuid(order_id, "order_id")
        order = await run_for_current_user(
            "track_order",
            lambda session, user: svc_get_order(session, user, order_uuid),
        )
        return map_order(order)

    @server.tool(
        name="cancel_order",
        description=(
            "Cancel an order when the lifecycle allows (PLACED, ACCEPTED, or PREPARING only)."
        ),
        annotations=ToolAnnotations(
            title="Cancel Order",
            read_only_hint=False,
            destructive_hint=True,
            idempotent_hint=False,
        ),
    )
    async def cancel_order(order_id: str) -> MCPCancelOrderResponse:
        order_uuid = _parse_uuid(order_id, "order_id")
        result = await run_for_current_user(
            "cancel_order",
            lambda session, user: svc_cancel_order(session, user, order_uuid),
        )
        return map_cancel(result)
