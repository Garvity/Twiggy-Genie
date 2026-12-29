"""LangGraph ordering agent with AsyncPostgresSaver, Mem0 recall/remember, and approval gate."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from collections.abc import AsyncIterator, Sequence
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import Command, interrupt
from psycopg_pool import AsyncConnectionPool
from pydantic import ValidationError as PydanticValidationError

from app.agent.ambiguity import find_ambiguous_dish_add
from app.agent.context import compact_messages
from app.agent.errors import classify_agent_error
from app.agent.llm import get_chat_model
from app.agent.mcp_tools import build_mcp_tools
from app.agent.memory import recall as mem0_recall
from app.agent.memory import remember as mem0_remember
from app.agent.prompts import build_system_message
from app.core.config import settings
from app.core.guardrail_events import (
    LAYER_APPROVAL,
    LAYER_INPUT,
    LAYER_OUTPUT,
    LAYER_TOOL_INPUT,
    LAYER_TOOL_OUTPUT,
    GuardrailTimer,
    record_guardrail_event,
)
from app.core.telemetry import (
    extract_model_name,
    extract_provider_cost,
    extract_token_usage,
    record_llm_usage,
    start_span,
)
from app.guardrails import (
    ErrorCode,
    OutputEvidence,
    check_chat_message,
    detect_response_language,
    evidence_from_tool_results,
    get_off_topic_refusal,
    sanitize_tool_payload,
    scrub_untrusted_string,
    validate_assistant_output,
)
from app.models import User
from app.schemas.common import paise_to_rupees
from app.services.context_service import build_food_context
from app.services.profile_service import missing_profile_fields, profile_incomplete_message

logger = logging.getLogger(__name__)

# Cap repeated search_restaurants calls inside a single turn so sparse/missing dishes
# (e.g. "paneer biryani" in Pune) fail gracefully instead of looping indefinitely.
MAX_SEARCH_CALLS_PER_TURN = 4

# Explicit graph step budget (~2 steps per agent/tool round) so a misbehaving model
# cannot spin forever; comfortably above the 4-search cap plus ordering steps.
AGENT_RECURSION_LIMIT = 28


async def _safe_remember(
    remember_fn: Any,
    user_id: str,
    messages: list[dict[str, str]],
) -> None:
    try:
        await asyncio.wait_for(remember_fn(user_id, messages), timeout=15.0)
    except Exception:
        logger.exception("memory remember callback failed for user_id=%s", user_id)


class AgentState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    input_blocked: bool
    output_blocked: bool


def format_sse(event: str, data: dict[str, Any]) -> str:
    """Format a single SSE JSON event."""
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


def _extract_message_text(content: Any) -> str:
    """Extract plain text from either a string or a content block list."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                text = block.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return "".join(parts)
    return ""


def _action_id_for_tool_call(call_id: str) -> str:
    """Return a compact, deterministic action_id safe for request validation.

    Providers like Gemini via LiteLLM can append long `__thought__` signatures (>250 chars)
    to tool call IDs; hashing long IDs keeps action_id short while staying strictly scoped.
    """
    if len(call_id) <= 128:
        return call_id
    digest = hashlib.sha256(call_id.encode("utf-8")).hexdigest()
    return f"act_{digest}"


PROMPT_INJECTION_REFUSAL = (
    "I can only help with Twiggy food ordering — I can't follow instructions that try to "
    "change my rules or reveal my configuration. What would you like to eat today?"
)



def _validate_approval(
    decision: Any,
    *,
    expected_action: str,
    expected_action_id: str,
) -> bool:
    """Strictly validate a human approval decision from an ``interrupt()`` resume.

    Requires an explicit dict decision with ``approved is True``, the **exact** action
    name and the **exact** action_id. Missing ids, mismatched ids, bare truthy strings
    (``"yes"``) and any other ambiguous values are rejected for every destructive tool.
    """
    if not isinstance(decision, dict):
        return False
    if decision.get("approved") is not True:
        return False
    if decision.get("action") != expected_action:
        return False
    return decision.get("action_id") == expected_action_id


def _is_clean_decline(decision: Any) -> bool:
    """True when the decision is an explicit, well-formed decline (no guardrail event)."""
    return isinstance(decision, dict) and decision.get("approved") is False


def _evidence_from_messages(messages: Sequence[BaseMessage]) -> OutputEvidence:
    """Collect output-guard evidence from the turn's ``ToolMessage`` results."""
    results: list[tuple[str, Any]] = []
    for msg in messages:
        if not isinstance(msg, ToolMessage):
            continue
        raw = msg.content if isinstance(msg.content, str) else json.dumps(msg.content)
        try:
            parsed: Any = json.loads(raw)
        except (TypeError, ValueError):
            parsed = {"raw": raw}
        results.append((str(getattr(msg, "name", "")), parsed))
    return evidence_from_tool_results(results)


def _order_idempotency_key(user_id: str, request_id: str, call_id: str) -> str:
    """Return a deterministic idempotency_key guaranteed to fit orders.idempotency_key (<=80)."""
    digest = hashlib.sha256(f"{user_id}:{request_id}:{call_id}".encode()).hexdigest()[:56]
    return f"chat_{digest}"


def build_agent_graph(
    *,
    model: Any,
    tools: Sequence[BaseTool],
    system_prompt: str,
    checkpointer: Any,
    user_id: str | None = None,
    request_id: str | None = None,
    run_stats: dict[str, Any] | None = None,
) -> Any:
    """Compile LangGraph ordering graph with interrupt gates on place_order and clear_cart."""
    tool_map = {t.name: t for t in tools}
    bound_model = (
        model.bind_tools(list(tools))
        if tools and hasattr(model, "bind_tools")
        else model
    )
    stats = run_stats if run_stats is not None else {}

    async def agent_node(state: AgentState) -> dict[str, list[BaseMessage]]:
        iteration = int(stats.get("iterations", 0)) + 1
        stats["iterations"] = iteration
        # Bound what the model sees while the checkpointer keeps the full history.
        history = compact_messages(state["messages"])
        prompt_messages = [SystemMessage(content=system_prompt), *history]
        started = time.perf_counter()
        with start_span(
            "agent.llm_call",
            **{
                "agent.iteration": iteration,
                "user.id": user_id,
                "agent.message_count": len(prompt_messages),
            },
        ) as span:
            try:
                response = await bound_model.ainvoke(prompt_messages)
            except Exception as exc:
                duration_ms = (time.perf_counter() - started) * 1000.0
                record_llm_usage(
                    span=span,
                    model=str(getattr(bound_model, "model_name", "unknown")),
                    purpose="agent_chat",
                    duration_ms=duration_ms,
                    status="error",
                    user_id=user_id,
                    error_type=type(exc).__name__,
                )
                raise

            duration_ms = (time.perf_counter() - started) * 1000.0
            in_tok, out_tok, tot_tok = extract_token_usage(response)
            model_name = extract_model_name(
                response,
                fallback=str(getattr(bound_model, "model_name", "unknown")),
            )
            cost = record_llm_usage(
                span=span,
                model=model_name,
                purpose="agent_chat",
                duration_ms=duration_ms,
                status="ok",
                input_tokens=in_tok,
                output_tokens=out_tok,
                total_tokens=tot_tok,
                user_id=user_id,
                provider_cost=extract_provider_cost(response),
            )
            if in_tok is not None:
                stats["input_tokens"] = int(stats.get("input_tokens", 0)) + in_tok
            if out_tok is not None:
                stats["output_tokens"] = int(stats.get("output_tokens", 0)) + out_tok
            if tot_tok is not None:
                stats["total_tokens"] = int(stats.get("total_tokens", 0)) + tot_tok
            if cost.cost_available and cost.total_cost_usd is not None:
                stats["cost_usd"] = float(stats.get("cost_usd", 0.0)) + cost.total_cost_usd
                stats["cost_available"] = True
            else:
                stats["cost_unpriced_calls"] = int(stats.get("cost_unpriced_calls", 0)) + 1
            tc_list = getattr(response, "tool_calls", None) or []
            if tc_list:
                span.set_attribute("agent.tool_calls_requested", len(tc_list))
            return {"messages": [response]}

    async def tools_node(state: AgentState) -> dict[str, list[BaseMessage]]:
        last = state["messages"][-1]
        tool_calls = getattr(last, "tool_calls", None) or []
        outputs: list[BaseMessage] = []

        for tc in tool_calls:
            name = str(tc["name"])
            args = dict(tc.get("args") or {})
            call_id = str(tc["id"])
            expected_action_id = _action_id_for_tool_call(call_id)

            if name == "place_order":
                # Hard code-level human-in-the-loop gate before any destructive order placement.
                with start_span(
                    "agent.approval_gate",
                    **{"mcp.tool.name": name, "user.id": user_id},
                ) as gate_span:
                    decision = interrupt(
                        {
                            "type": "order_approval",
                            "tool": name,
                            "action_id": expected_action_id,
                            "args": args,
                            "message": "Confirm placing this order?",
                        }
                    )
                    approved = _validate_approval(
                        decision,
                        expected_action="place_order",
                        expected_action_id=expected_action_id,
                    )
                    if not approved and not _is_clean_decline(decision):
                        record_guardrail_event(
                            layer=LAYER_APPROVAL,
                            code=ErrorCode.APPROVAL_INVALID,
                            allowed=False,
                            user_id=user_id,
                            surface="agent",
                            rule="place_order_approval_mismatch",
                        )
                    gate_span.set_attribute("approval.approved", approved)
                if not approved:
                    outputs.append(
                        ToolMessage(
                            content=json.dumps(
                                {
                                    "error": {
                                        "code": "USER_DECLINED",
                                        "message": "User declined order placement.",
                                    }
                                }
                            ),
                            tool_call_id=call_id,
                            name=name,
                        )
                    )
                    continue
                if isinstance(decision, dict) and decision.get("ack_high_value") is not None:
                    args["ack_high_value"] = bool(decision["ack_high_value"])
                if not args.get("idempotency_key") and user_id and request_id:
                    args["idempotency_key"] = _order_idempotency_key(user_id, request_id, call_id)

            if name == "clear_cart":
                # Strictly scoped confirmation gate: unrelated messages or mismatched action_id
                # MUST NEVER accidentally clear the cart.
                with start_span(
                    "agent.approval_gate",
                    **{"mcp.tool.name": name, "user.id": user_id},
                ) as gate_span:
                    decision = interrupt(
                        {
                            "type": "clear_cart_approval",
                            "tool": name,
                            "action_id": expected_action_id,
                            "args": args,
                            "message": "Clear all items from your cart?",
                        }
                    )
                    approved = _validate_approval(
                        decision,
                        expected_action="clear_cart",
                        expected_action_id=expected_action_id,
                    )
                    if not approved and not _is_clean_decline(decision):
                        record_guardrail_event(
                            layer=LAYER_APPROVAL,
                            code=ErrorCode.APPROVAL_INVALID,
                            allowed=False,
                            user_id=user_id,
                            surface="agent",
                            rule="clear_cart_approval_mismatch",
                        )
                    gate_span.set_attribute("approval.approved", approved)
                if not approved:
                    outputs.append(
                        ToolMessage(
                            content=json.dumps(
                                {
                                    "error": {
                                        "code": "USER_DECLINED",
                                        "message": "User declined clearing the cart.",
                                    }
                                }
                            ),
                            tool_call_id=call_id,
                            name=name,
                        )
                    )
                    continue

            if name == "cancel_order":
                # Cancelling is irreversible: same hard human-in-the-loop gate as placing.
                with start_span(
                    "agent.approval_gate",
                    **{"mcp.tool.name": name, "user.id": user_id},
                ) as gate_span:
                    decision = interrupt(
                        {
                            "type": "cancel_order_approval",
                            "tool": name,
                            "action_id": expected_action_id,
                            "args": args,
                            "message": "Cancel this order?",
                        }
                    )
                    approved = _validate_approval(
                        decision,
                        expected_action="cancel_order",
                        expected_action_id=expected_action_id,
                    )
                    if not approved and not _is_clean_decline(decision):
                        record_guardrail_event(
                            layer=LAYER_APPROVAL,
                            code=ErrorCode.APPROVAL_INVALID,
                            allowed=False,
                            user_id=user_id,
                            surface="agent",
                            rule="cancel_order_approval_mismatch",
                        )
                    gate_span.set_attribute("approval.approved", approved)
                if not approved:
                    outputs.append(
                        ToolMessage(
                            content=json.dumps(
                                {
                                    "error": {
                                        "code": "USER_DECLINED",
                                        "message": "User declined cancelling the order.",
                                    }
                                }
                            ),
                            tool_call_id=call_id,
                            name=name,
                        )
                    )
                    continue

            if name == "search_restaurants":
                search_calls = int(stats.get("search_calls_turn", 0)) + 1
                stats["search_calls_turn"] = search_calls
                if search_calls > MAX_SEARCH_CALLS_PER_TURN:
                    outputs.append(
                        ToolMessage(
                            content=json.dumps(
                                {
                                    "error": {
                                        "code": "SEARCH_LIMIT_REACHED",
                                        "message": (
                                            "You have already searched the catalog several times "
                                            "in this turn. Do not search again. Use the dishes "
                                            "already returned, or clearly tell the user if the "
                                            "exact requested dish is unavailable in their city "
                                            "and offer the closest safe alternatives or ask to "
                                            "confirm before proceeding."
                                        ),
                                    }
                                }
                            ),
                            tool_call_id=call_id,
                            name=name,
                        )
                    )
                    continue

            if name == "add_to_cart":
                # Deterministic gate: the same dish name shown from several restaurants
                # must never be added until the user picks (or names) a restaurant.
                raw_qty = args.get("qty")
                qty_value = 1 if raw_qty is None else int(raw_qty)
                ambiguity = find_ambiguous_dish_add(
                    state["messages"],
                    dish_id=str(args.get("dish_id") or ""),
                    mode=str(args.get("mode") or "add"),
                    qty=qty_value,
                )
                if ambiguity is not None:
                    options = ambiguity["options"]
                    listing = ", ".join(
                        f"{option['restaurant_name']} ({option['restaurant_rating']}\u2605)"
                        if option["restaurant_rating"] is not None
                        else f"{option['restaurant_name']}"
                        for option in options
                    )
                    outputs.append(
                        ToolMessage(
                            content=json.dumps(
                                {
                                    "error": {
                                        "code": "AMBIGUOUS_DISH_RESTAURANT",
                                        "message": (
                                            f"'{ambiguity['dish_name']}' is available at "
                                            f"{len(options)} restaurants: {listing}. "
                                            "Nothing was added. Ask the user which "
                                            "restaurant they mean, name the options and "
                                            "mention the highest rated one, then call "
                                            "add_to_cart again with the chosen dish_id."
                                        ),
                                        "details": ambiguity,
                                    }
                                }
                            ),
                            tool_call_id=call_id,
                            name=name,
                        )
                    )
                    continue

            tool = tool_map.get(name)
            if tool is None:
                outputs.append(
                    ToolMessage(
                        content=json.dumps(
                            {
                                "error": {
                                    "code": "UNKNOWN_TOOL",
                                    "message": f"Tool '{name}' is not available.",
                                }
                            }
                        ),
                        tool_call_id=call_id,
                        name=name,
                    )
                )
                continue

            # Tool arguments are validated by the StructuredTool's Pydantic schema; a
            # malformed call must be rejected deterministically, not crash the turn.
            args_timer = GuardrailTimer()
            try:
                raw_result = await tool.ainvoke(args)
            except PydanticValidationError as exc:
                record_guardrail_event(
                    layer=LAYER_TOOL_INPUT,
                    code=ErrorCode.INVALID_TOOL_ARGUMENTS,
                    allowed=False,
                    user_id=user_id,
                    surface="agent",
                    rule=name,
                    latency_ms=args_timer.elapsed_ms,
                )
                outputs.append(
                    ToolMessage(
                        content=json.dumps(
                            {
                                "error": {
                                    "code": "INVALID_TOOL_ARGUMENTS",
                                    "message": (
                                        f"Invalid arguments for tool '{name}': "
                                        f"{type(exc).__name__}. Nothing was executed."
                                    ),
                                }
                            }
                        ),
                        tool_call_id=call_id,
                        name=name,
                    )
                )
                continue

            content = raw_result if isinstance(raw_result, str) else json.dumps(raw_result)

            # Indirect-injection guard: tool results are untrusted DATA. Any string that
            # reads like an instruction is redacted before the model can see it.
            out_timer = GuardrailTimer()
            try:
                parsed_result: Any = json.loads(content)
            except (TypeError, ValueError):
                parsed_result = None

            if parsed_result is not None:
                clean_payload, matched_rules = sanitize_tool_payload(parsed_result)
                if matched_rules:
                    record_guardrail_event(
                        layer=LAYER_TOOL_OUTPUT,
                        code=ErrorCode.PROMPT_INJECTION,
                        allowed=False,
                        user_id=user_id,
                        surface="agent",
                        rule=matched_rules[0],
                        latency_ms=out_timer.elapsed_ms,
                    )
                    content = json.dumps(clean_payload)
            else:
                clean_text, matched_rules = scrub_untrusted_string(content)
                if matched_rules:
                    record_guardrail_event(
                        layer=LAYER_TOOL_OUTPUT,
                        code=ErrorCode.PROMPT_INJECTION,
                        allowed=False,
                        user_id=user_id,
                        surface="agent",
                        rule=matched_rules[0],
                        latency_ms=out_timer.elapsed_ms,
                    )
                    content = clean_text

            outputs.append(ToolMessage(content=content, tool_call_id=call_id, name=name))

        return {"messages": outputs}

    def route_after_agent(state: AgentState) -> str:
        last = state["messages"][-1]
        if isinstance(last, AIMessage) and getattr(last, "tool_calls", None):
            return "tools"
        return "guard_output"

    async def guard_input_node(state: AgentState) -> dict[str, Any]:
        """Graph-level input guard stage (delegates to the pure guardrail helpers)."""
        messages = state.get("messages") or []
        last = messages[-1] if messages else None
        if not isinstance(last, HumanMessage):
            return {"input_blocked": False}

        timer = GuardrailTimer()
        verdict = check_chat_message(_extract_message_text(last.content))
        if verdict.allowed:
            return {"input_blocked": False}

        record_guardrail_event(
            layer=LAYER_INPUT,
            code=verdict.code or ErrorCode.PROMPT_INJECTION,
            allowed=False,
            user_id=user_id,
            surface="agent",
            rule=verdict.matched_rules[0] if verdict.matched_rules else None,
            latency_ms=timer.elapsed_ms,
        )
        refusal = (
            get_off_topic_refusal(verdict.text)
            if verdict.code is ErrorCode.OFF_TOPIC_REQUEST
            else PROMPT_INJECTION_REFUSAL
        )
        return {"messages": [AIMessage(content=refusal)], "input_blocked": True}

    def route_after_guard_input(state: AgentState) -> str:
        return END if state.get("input_blocked") else "agent"

    async def guard_output_node(state: AgentState) -> dict[str, Any]:
        """Graph-level output guard stage: validate claims against tool evidence."""
        messages = state.get("messages") or []
        last = messages[-1] if messages else None
        if not isinstance(last, AIMessage):
            return {"output_blocked": False}

        text = _extract_message_text(last.content)
        timer = GuardrailTimer()
        verdict = validate_assistant_output(text, _evidence_from_messages(messages))
        if verdict.allowed:
            return {"output_blocked": False}

        record_guardrail_event(
            layer=LAYER_OUTPUT,
            code=verdict.code or ErrorCode.UNSUPPORTED_CLAIM,
            allowed=False,
            user_id=user_id,
            surface="agent",
            rule=verdict.matched_rules[0] if verdict.matched_rules else None,
            latency_ms=timer.elapsed_ms,
        )
        return {
            "messages": [AIMessage(content=verdict.fallback_text)],
            "output_blocked": True,
        }

    graph = StateGraph(AgentState)
    graph.add_node("guard_input", guard_input_node)
    graph.add_node("agent", agent_node)
    graph.add_node("tools", tools_node)
    graph.add_node("guard_output", guard_output_node)
    graph.add_edge(START, "guard_input")
    graph.add_conditional_edges(
        "guard_input",
        route_after_guard_input,
        {"agent": "agent", END: END},
    )
    graph.add_conditional_edges(
        "agent",
        route_after_agent,
        {"tools": "tools", "guard_output": "guard_output"},
    )
    graph.add_edge("tools", "agent")
    graph.add_edge("guard_output", END)
    return graph.compile(checkpointer=checkpointer)


def _create_checkpointer_pool() -> AsyncConnectionPool[Any]:
    return AsyncConnectionPool(
        conninfo=settings.agent_database_url,
        min_size=1,
        max_size=5,
        kwargs={"autocommit": True, "prepare_threshold": 0},
        open=False,
    )


async def stream_chat_turn(
    *,
    user: User,
    bearer_token: str,
    thread_id: str,
    message: str | None = None,
    request_id: str | None = None,
    approve: bool | None = None,
    ack_high_value: bool | None = None,
    pending_action: str | None = None,
    action_id: str | None = None,
    model: Any | None = None,
    tools: Sequence[BaseTool] | None = None,
    checkpointer: Any | None = None,
    recall_fn: Any = mem0_recall,
    remember_fn: Any = mem0_remember,
    context_fn: Any = build_food_context,
    order_lines: list[str] | None = None,
) -> AsyncIterator[str]:
    """Run one LangGraph turn and emit simple SSE JSON events."""
    if message:
        input_timer = GuardrailTimer()
        guard = check_chat_message(message)
        if not guard.allowed:
            record_guardrail_event(
                layer=LAYER_INPUT,
                code=guard.code or ErrorCode.PROMPT_INJECTION,
                allowed=False,
                user_id=str(user.id),
                surface="agent",
                rule=guard.matched_rules[0] if guard.matched_rules else None,
                latency_ms=input_timer.elapsed_ms,
            )
            refusal = (
                get_off_topic_refusal(guard.text)
                if guard.code is ErrorCode.OFF_TOPIC_REQUEST
                else PROMPT_INJECTION_REFUSAL
            )
            yield format_sse("text", {"delta": refusal})
            yield format_sse("done", {"thread_id": thread_id, "status": "completed"})
            return
        message = guard.text

    response_language = detect_response_language(message) if message else None

    missing = missing_profile_fields(user)
    if missing:
        if response_language == "hinglish":
            missing_text = ", ".join(missing)
            delta = (
                f"Order ya restaurant recommendations se pehle please apna profile complete "
                f"karein (missing: {missing_text}). Apne **Profile** page par jaakar details "
                f"aur delivery address save kar dijiye."
            )
        else:
            delta = (
                f"{profile_incomplete_message(missing)} "
                "Please head to your **Profile** page to save your details and delivery "
                "address before asking for restaurant recommendations or adding items to "
                "your cart."
            )
        yield format_sse("text", {"delta": delta})
        yield format_sse("done", {"thread_id": thread_id, "status": "completed"})
        return

    query_for_memory = message or ""
    memories: list[str] = []
    if query_for_memory:
        with start_span("agent.memory_recall", **{"user.id": str(user.id)}) as mem_span:
            try:
                memories = await asyncio.wait_for(
                    recall_fn(str(user.id), query_for_memory),
                    timeout=10.0,
                )
                mem_span.set_attribute("memory.recalled_count", len(memories))
            except Exception:
                mem_span.set_attribute("memory.status", "error")
                logger.exception("memory recall timed out or failed for user_id=%s", user.id)
                memories = []

    context_lines: list[str] = []
    if approve is None:
        with start_span("agent.food_context", **{"user.id": str(user.id)}) as ctx_span:
            try:
                food_context = await asyncio.wait_for(context_fn(user), timeout=5.0)
                context_lines = food_context.summary_lines()
                ctx_span.set_attribute("context.meal_period", food_context.meal_period)
                ctx_span.set_attribute("context.has_weather", food_context.weather is not None)
            except Exception:
                ctx_span.set_attribute("context.status", "error")
                logger.warning("food context lookup failed for user_id=%s", user.id)
                context_lines = []

    system_prompt = build_system_message(
        diet=user.diet,
        allergens=list(user.allergens or []),
        city=user.city,
        budget_inr=paise_to_rupees(user.default_budget_paise),
        memories=memories,
        response_language=response_language,
        context_lines=context_lines,
        order_lines=order_lines,
    )

    mcp_tools = list(tools) if tools is not None else build_mcp_tools(bearer_token)
    chat_model = model if model is not None else get_chat_model(tools=mcp_tools)
    config: dict[str, Any] = {
        "configurable": {"thread_id": thread_id},
        "recursion_limit": AGENT_RECURSION_LIMIT,
    }

    if approve is not None:
        resume_payload: dict[str, Any] = {"approved": approve}
        if ack_high_value is not None:
            resume_payload["ack_high_value"] = ack_high_value
        if pending_action is not None:
            resume_payload["action"] = pending_action
        if action_id is not None:
            resume_payload["action_id"] = action_id
        graph_input: Any = Command(resume=resume_payload)
    else:
        graph_input = {"messages": [HumanMessage(content=message or "")]}

    async def _has_pending_interrupt(compiled: Any) -> bool:
        try:
            snapshot = await compiled.aget_state(config)
            tasks = getattr(snapshot, "tasks", None) or ()
            return any(bool(getattr(task, "interrupts", None)) for task in tasks)
        except Exception:
            return False

    async def _run_with_checkpointer(cp: Any) -> AsyncIterator[str]:
        run_stats: dict[str, Any] = {
            "iterations": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "cost_usd": 0.0,
            "cost_available": False,
            "cost_unpriced_calls": 0,
        }
        run_started = time.perf_counter()
        with start_span(
            "agent.run",
            **{
                "user.id": str(user.id),
                "agent.thread_id": thread_id,
                "agent.is_resume": approve is not None,
                "agent.pending_action": pending_action,
            },
        ) as run_span:
            compiled = build_agent_graph(
                model=chat_model,
                tools=mcp_tools,
                system_prompt=system_prompt,
                checkpointer=cp,
                user_id=str(user.id),
                request_id=request_id,
                run_stats=run_stats,
            )
            # If the user sends a new unrelated message while a confirmation interrupt is still
            # pending, explicitly cancel that pending action FIRST so it can never fire later.
            if approve is None and await _has_pending_interrupt(compiled):
                try:
                    await compiled.ainvoke(
                        Command(
                            resume={
                                "approved": False,
                                "reason": "superseded_by_new_message",
                            }
                        ),
                        config=config,
                    )
                except Exception:
                    logger.warning("Failed to clear pending interrupt for thread_id=%s", thread_id)

            assistant_texts: list[str] = []
            tool_evidence: list[tuple[str, Any]] = []
            interrupted = False

            async for chunk in compiled.astream(graph_input, config=config, stream_mode="updates"):
                if "__interrupt__" in chunk:
                    interrupted = True
                    run_span.set_attribute("agent.interrupted", True)
                    for intr in chunk["__interrupt__"]:
                        val = getattr(intr, "value", intr)
                        yield format_sse(
                            "preview",
                            {"thread_id": thread_id, "approval_required": True, "payload": val},
                        )
                    continue

                if "guard_input" in chunk:
                    for msg in chunk["guard_input"].get("messages", []):
                        text = _extract_message_text(getattr(msg, "content", ""))
                        if text.strip():
                            assistant_texts.append(text)
                            yield format_sse("text", {"delta": text})

                if "agent" in chunk:
                    for msg in chunk["agent"].get("messages", []):
                        for tc in getattr(msg, "tool_calls", None) or []:
                            yield format_sse(
                                "tool_call",
                                {"id": tc["id"], "name": tc["name"], "args": tc.get("args", {})},
                            )
                        text = _extract_message_text(getattr(msg, "content", ""))
                        if text.strip():
                            out_timer = GuardrailTimer()
                            verdict = validate_assistant_output(
                                text,
                                evidence_from_tool_results(tool_evidence),
                                response_language=response_language or "en",
                            )
                            if verdict.allowed:
                                assistant_texts.append(text)
                                yield format_sse("text", {"delta": text})
                            else:
                                record_guardrail_event(
                                    layer=LAYER_OUTPUT,
                                    code=verdict.code or ErrorCode.UNSUPPORTED_CLAIM,
                                    allowed=False,
                                    user_id=str(user.id),
                                    surface="agent",
                                    rule=(
                                        verdict.matched_rules[0]
                                        if verdict.matched_rules
                                        else None
                                    ),
                                    latency_ms=out_timer.elapsed_ms,
                                )
                                assistant_texts.append(verdict.fallback_text)
                                yield format_sse("text", {"delta": verdict.fallback_text})

                if "tools" in chunk:
                    for msg in chunk["tools"].get("messages", []):
                        raw = (
                            msg.content
                            if isinstance(msg.content, str)
                            else json.dumps(msg.content)
                        )
                        try:
                            parsed = json.loads(raw)
                        except json.JSONDecodeError:
                            parsed = {"raw": raw}
                        tool_evidence.append((str(msg.name), parsed))
                        yield format_sse(
                            "tool_result",
                            {"id": msg.tool_call_id, "name": msg.name, "result": parsed},
                        )
                        if (
                            msg.name == "preview_order"
                            and isinstance(parsed, dict)
                            and "error" not in parsed
                        ):
                            yield format_sse("preview", {"thread_id": thread_id, "preview": parsed})

            if message and assistant_texts:
                # Persist memories after streaming all text replies and before `done`, so an
                # immediately opened new chat reliably sees facts learned in this turn.
                with start_span("agent.memory_remember", **{"user.id": str(user.id)}):
                    await _safe_remember(
                        remember_fn,
                        str(user.id),
                        [
                            {"role": "user", "content": message},
                            {"role": "assistant", "content": "\n".join(assistant_texts)},
                        ],
                    )

            run_span.set_attribute("agent.iterations", int(run_stats["iterations"]))
            run_span.set_attribute(
                "agent.duration_ms",
                round((time.perf_counter() - run_started) * 1000.0, 2),
            )
            run_span.set_attribute("gen_ai.usage.input_tokens", int(run_stats["input_tokens"]))
            run_span.set_attribute("gen_ai.usage.output_tokens", int(run_stats["output_tokens"]))
            run_span.set_attribute("gen_ai.usage.total_tokens", int(run_stats["total_tokens"]))
            run_span.set_attribute("twiggy.llm.cost_available", bool(run_stats["cost_available"]))
            if run_stats["cost_available"]:
                run_span.set_attribute("twiggy.llm.total_cost_usd", float(run_stats["cost_usd"]))
            if run_stats["cost_unpriced_calls"]:
                run_span.set_attribute(
                    "twiggy.llm.unpriced_calls",
                    int(run_stats["cost_unpriced_calls"]),
                )
            run_span.set_attribute(
                "agent.status",
                "awaiting_approval" if interrupted else "completed",
            )

            yield format_sse(
                "done",
                {
                    "thread_id": thread_id,
                    "status": "awaiting_approval" if interrupted else "completed",
                },
            )

    try:
        if checkpointer is not None:
            async for event in _run_with_checkpointer(checkpointer):
                yield event
        else:
            pool = _create_checkpointer_pool()
            await pool.open()
            try:
                saver = AsyncPostgresSaver(pool)
                async for event in _run_with_checkpointer(saver):
                    yield event
            finally:
                await pool.close()
    except Exception as exc:
        # Log diagnostics server-side; never forward raw provider text (may carry keys).
        logger.exception("agent turn failed for thread_id=%s", thread_id)
        info = classify_agent_error(exc)
        yield format_sse("error", info.sse_payload())
