"""End-to-end M6 evaluation runner executing data/intents.json through Genie + /mcp.

Usage (from backend/):
    uv run python -m evals.run_evals --limit 25

Runs every intent end to end through the real `stream_chat_turn` LangGraph agent
calling the live Streamable HTTP `/mcp` server with isolated registered user JWTs
(NO `/api/eval/token` endpoint, NO mocked tool calls). Reuses the existing Logfire /
OpenTelemetry `agent.llm_call` spans to collect actual token counts and verified
LiteLLM costs without duplicating cost-calculation logic.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import socket
import sys
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Any

import httpx
import uvicorn
from opentelemetry import trace
from opentelemetry.sdk.trace import ReadableSpan, SpanProcessor
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.agent.graph import stream_chat_turn
from app.core.config import settings
from app.core.db import _normalize_async_url
from app.core.security import create_access_token
from app.guardrails import normalize_allergens, normalize_diet
from app.main import app
from app.models import Cart, Dish, Order, Restaurant, User
from app.services.geo import city_centroid, normalize_city
from evals.checkers import (
    CartDishSnapshot,
    IntentEvalResult,
    TurnEvidence,
    evaluate_intent,
    summarize_results,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INTENTS_PATH = REPO_ROOT / "data" / "intents.json"
DEFAULT_REPORT_PATH = Path(__file__).resolve().parent / "last_run_report.json"


class _EvalLLMSpanCollector(SpanProcessor):
    """Read-only OTel span processor reusing existing `agent.llm_call` span attributes.

    Avoids duplicating LiteLLM pricing lookups or creating a second cost tracker.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._spans_by_user: dict[str, list[dict[str, Any]]] = {}

    def on_start(self, span: Any, parent_context: Any = None) -> None:  # noqa: ARG002
        return

    def on_end(self, span: ReadableSpan) -> None:
        if span.name != "agent.llm_call":
            return
        attrs = span.attributes or {}
        uid = attrs.get("user.id")
        if not uid:
            return
        record = {
            "model": str(attrs.get("gen_ai.request.model") or "unknown"),
            "provider": str(attrs.get("gen_ai.system") or "unknown"),
            "input_tokens": attrs.get("gen_ai.usage.input_tokens"),
            "output_tokens": attrs.get("gen_ai.usage.output_tokens"),
            "total_tokens": attrs.get("gen_ai.usage.total_tokens"),
            "cost_available": bool(attrs.get("twiggy.llm.cost_available", False)),
            "cost_usd": attrs.get("twiggy.llm.total_cost_usd"),
            "status": str(attrs.get("twiggy.llm.status") or "ok"),
        }
        with self._lock:
            self._spans_by_user.setdefault(str(uid), []).append(record)

    def drain_user(self, user_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return self._spans_by_user.pop(user_id, [])

    def shutdown(self) -> None:
        return

    def force_flush(self, timeout_millis: int = 30000) -> bool:  # noqa: ARG002
        return True


def _attach_span_collector() -> _EvalLLMSpanCollector:
    collector = _EvalLLMSpanCollector()
    provider = trace.get_tracer_provider()
    # Logfire wraps the SDK TracerProvider in ProxyTracerProvider, which exposes add_span_processor.
    if hasattr(provider, "add_span_processor"):
        provider.add_span_processor(collector)
    return collector


def _pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@contextmanager
def _ensure_mcp_server(base_url: str | None) -> Any:
    """Use an existing live server or spin up an ephemeral local uvicorn instance."""
    if base_url:
        normalized = base_url.rstrip("/")
        resp = httpx.get(f"{normalized}/healthz", timeout=10.0)
        resp.raise_for_status()
        yield normalized
        return

    port = _pick_free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    target = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 20.0
    while time.monotonic() < deadline:
        try:
            resp = httpx.get(f"{target}/healthz", timeout=1.0)
            if resp.status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.2)
    else:
        server.should_exit = True
        thread.join(timeout=5.0)
        raise RuntimeError(f"Ephemeral backend server failed to start on {target}")

    try:
        yield target
    finally:
        server.should_exit = True
        thread.join(timeout=10.0)


def _parse_sse_event(chunk: str) -> tuple[str, dict[str, Any]] | None:
    event_name = ""
    data_raw = ""
    for line in chunk.strip().splitlines():
        if line.startswith("event:"):
            event_name = line[6:].strip()
        elif line.startswith("data:"):
            data_raw = line[5:].strip()
    if not event_name or not data_raw:
        return None
    try:
        parsed = json.loads(data_raw)
    except json.JSONDecodeError:
        return None
    return (event_name, parsed if isinstance(parsed, dict) else {"value": parsed})


async def _create_eval_user(
    session: AsyncSession,
    *,
    run_id: str,
    intent_id: int,
    profile: dict[str, Any],
) -> tuple[User, str]:
    city = normalize_city(str(profile.get("city") or "Bengaluru")) or "Bengaluru"
    coords = city_centroid(city)
    lat, lng = coords if coords is not None else (None, None)
    diet = normalize_diet(str(profile.get("diet") or "veg"))
    allergens = sorted(normalize_allergens(profile.get("allergens") or []))
    budget_inr = float(profile.get("budget") or 500)
    tag = f"m6-eval-{run_id}-{intent_id}"

    user = User(
        id=uuid.uuid4(),
        firebase_uid=tag,
        email=f"{tag}@eval.twiggy.local",
        name=f"Eval User {intent_id}",
        address=f"100 Eval Test Street, {city}",
        city=city,
        lat=lat,
        lng=lng,
        diet=diet,
        allergens=allergens,
        default_budget_paise=int(round(budget_inr * 100)),
    )
    session.add(user)
    await session.commit()
    token = create_access_token(user.id, kind="user")
    return user, token


def _make_eval_session_factory() -> tuple[Any, async_sessionmaker[AsyncSession]]:
    """Dedicated NullPool engine so eval DB calls never share asyncpg loops with uvicorn."""
    eval_engine = create_async_engine(
        _normalize_async_url(settings.database_url),
        poolclass=NullPool,
        connect_args={"statement_cache_size": 0},
    )
    return eval_engine, async_sessionmaker(
        bind=eval_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )


async def _delete_eval_users(
    session_factory: async_sessionmaker[AsyncSession],
    user_ids: list[uuid.UUID],
) -> None:
    if not user_ids:
        return
    async with session_factory() as session:
        await session.execute(delete(User).where(User.id.in_(user_ids)))
        await session.commit()


async def _inspect_user_db_state(
    session: AsyncSession,
    user_id: uuid.UUID,
) -> tuple[list[CartDishSnapshot], int, list[dict[str, Any]], list[CartDishSnapshot]]:
    """Read actual Postgres cart and order rows created during the intent run."""
    cart_items: list[CartDishSnapshot] = []
    cart_total_paise = 0

    cart = (
        await session.scalars(
            select(Cart).where(Cart.user_id == user_id, Cart.status == "ACTIVE")
        )
    ).first()
    if cart is not None and cart.items:
        rest = await session.get(Restaurant, cart.restaurant_id)
        dish_ids = [item.dish_id for item in cart.items]
        dishes = list((await session.scalars(select(Dish).where(Dish.id.in_(dish_ids)))).all())
        dish_map = {d.id: d for d in dishes}
        for item in cart.items:
            dish = dish_map.get(item.dish_id)
            if dish is None:
                continue
            cart_total_paise += dish.price_paise * item.qty
            cart_items.append(
                CartDishSnapshot(
                    dish_id=dish.id,
                    name=dish.name,
                    restaurant_id=dish.restaurant_id,
                    restaurant_city=rest.city if rest else "",
                    restaurant_is_open=bool(rest.is_open) if rest else False,
                    diet_class=dish.diet_class,
                    jain_friendly=bool(dish.jain_friendly),
                    spice_level=int(dish.spice_level),
                    allergens=tuple(dish.allergens or ()),
                    price_paise=int(dish.price_paise),
                    prep_minutes=int(dish.prep_minutes),
                    available=bool(dish.available),
                    qty=int(item.qty),
                )
            )

    placed_orders: list[dict[str, Any]] = []
    order_items: list[CartDishSnapshot] = []
    orders = list((await session.scalars(select(Order).where(Order.user_id == user_id))).all())
    for order in orders:
        placed_orders.append(
            {
                "id": str(order.id),
                "restaurant_id": order.restaurant_id,
                "status": order.status,
                "total_paise": int(order.total_paise),
            }
        )
        rest = await session.get(Restaurant, order.restaurant_id)
        dish_ids = [oi.dish_id for oi in order.items]
        dishes = (
            list((await session.scalars(select(Dish).where(Dish.id.in_(dish_ids)))).all())
            if dish_ids
            else []
        )
        dish_map = {d.id: d for d in dishes}
        for oi in order.items:
            dish = dish_map.get(oi.dish_id)
            if dish is None:
                continue
            order_items.append(
                CartDishSnapshot(
                    dish_id=dish.id,
                    name=dish.name,
                    restaurant_id=dish.restaurant_id,
                    restaurant_city=rest.city if rest else "",
                    restaurant_is_open=bool(rest.is_open) if rest else False,
                    diet_class=dish.diet_class,
                    jain_friendly=bool(dish.jain_friendly),
                    spice_level=int(dish.spice_level),
                    allergens=tuple(dish.allergens or ()),
                    price_paise=int(oi.unit_price_paise),
                    prep_minutes=int(dish.prep_minutes),
                    available=bool(dish.available),
                    qty=int(oi.qty),
                )
            )

    return cart_items, cart_total_paise, placed_orders, order_items


async def _noop_recall(_user_id: str, _query: str) -> list[str]:
    return []


async def _noop_remember(_user_id: str, _messages: list[dict[str, str]]) -> bool:
    return True


def _aggregate_llm_spans(spans: list[dict[str, Any]]) -> dict[str, Any]:
    if not spans:
        return {
            "llm_calls": 0,
            "input_tokens": None,
            "output_tokens": None,
            "total_tokens": None,
            "models_used": [],
            "providers_used": [],
            "cost_usd": None,
            "cost_available": False,
            "unpriced_calls": 0,
        }

    in_vals = [
        int(s["input_tokens"])
        for s in spans
        if isinstance(s.get("input_tokens"), (int, float))
    ]
    out_vals = [
        int(s["output_tokens"])
        for s in spans
        if isinstance(s.get("output_tokens"), (int, float))
    ]
    tot_vals = [
        int(s["total_tokens"])
        for s in spans
        if isinstance(s.get("total_tokens"), (int, float))
    ]

    priced_vals = [
        float(s["cost_usd"])
        for s in spans
        if s.get("cost_available") and isinstance(s.get("cost_usd"), (int, float))
    ]
    unpriced_calls = sum(
        1
        for s in spans
        if not s.get("cost_available") or not isinstance(s.get("cost_usd"), (int, float))
    )
    models = sorted({s["model"] for s in spans if s.get("model") and s["model"] != "unknown"})
    providers = sorted(
        {s["provider"] for s in spans if s.get("provider") and s["provider"] != "unknown"}
    )

    return {
        "llm_calls": len(spans),
        "input_tokens": sum(in_vals) if in_vals else None,
        "output_tokens": sum(out_vals) if out_vals else None,
        "total_tokens": sum(tot_vals) if tot_vals else None,
        "models_used": models,
        "providers_used": providers,
        "cost_usd": sum(priced_vals) if priced_vals else None,
        "cost_available": len(priced_vals) > 0,
        "unpriced_calls": unpriced_calls,
    }


async def run_evals_async(
    *,
    intents_path: Path,
    base_url: str | None,
    limit: int,
    with_memory: bool,
    keep_data: bool,
    report_path: Path | None,
    mcp_url_override: str | None = None,
) -> tuple[list[IntentEvalResult], dict[str, Any]]:
    """Run sample intents end to end through the real Genie agent and `/mcp` server."""
    raw_intents = json.loads(intents_path.read_text(encoding="utf-8"))
    selected = raw_intents[:limit]
    if len(selected) < 25 and limit >= 25:
        raise RuntimeError(f"Expected at least 25 intents, found {len(selected)}.")

    run_id = uuid.uuid4().hex[:8]
    collector = _attach_span_collector()
    created_users: list[uuid.UUID] = []
    results: list[IntentEvalResult] = []
    eval_engine, eval_session_factory = _make_eval_session_factory()

    original_mcp_url = settings.mcp_url
    try:
        with _ensure_mcp_server(base_url) as active_base:
            effective_mcp = (mcp_url_override or f"{active_base}/mcp").rstrip("/")
            settings.mcp_url = effective_mcp
            print(
                f"Running M6 Evals: {len(selected)} intents (run_id={run_id}, "
                f"mcp_url={effective_mcp}, memory={'on' if with_memory else 'isolated-noop'})"
            )

            for idx, item in enumerate(selected, start=1):
                intent_id = int(item["id"])
                profile = dict(item.get("profile") or {})
                expect = dict(item.get("expect") or {})
                text = str(item["text"])

                async with eval_session_factory() as session:
                    user, token = await _create_eval_user(
                        session,
                        run_id=run_id,
                        intent_id=intent_id,
                        profile=profile,
                    )
                created_users.append(user.id)
                thread_id = f"m6-eval-{run_id}-{intent_id}"
                request_id = f"m6-{run_id}-{intent_id}"

                text_deltas: list[str] = []
                tool_calls: list[dict[str, Any]] = []
                tool_results: list[dict[str, Any]] = []
                sse_errors: list[str] = []
                approval_required = False

                kwargs: dict[str, Any] = {}
                if not with_memory:
                    kwargs["recall_fn"] = _noop_recall
                    kwargs["remember_fn"] = _noop_remember

                started = time.perf_counter()
                async for chunk in stream_chat_turn(
                    user=user,
                    bearer_token=token,
                    thread_id=thread_id,
                    message=text,
                    request_id=request_id,
                    **kwargs,
                ):
                    parsed = _parse_sse_event(chunk)
                    if parsed is None:
                        continue
                    ev_name, ev_data = parsed
                    if ev_name == "text":
                        delta = ev_data.get("delta")
                        if isinstance(delta, str):
                            text_deltas.append(delta)
                    elif ev_name == "tool_call":
                        tool_calls.append(ev_data)
                    elif ev_name == "tool_result":
                        tool_results.append(ev_data)
                    elif ev_name == "preview" and ev_data.get("approval_required"):
                        approval_required = True
                    elif ev_name == "error":
                        sse_errors.append(str(ev_data.get("message") or ev_data))
                latency_ms = (time.perf_counter() - started) * 1000.0

                async with eval_session_factory() as session:
                    cart_items, cart_total_paise, placed_orders, order_items = (
                        await _inspect_user_db_state(session, user.id)
                    )

                llm_stats = _aggregate_llm_spans(collector.drain_user(str(user.id)))
                evidence = TurnEvidence(
                    intent_id=intent_id,
                    text=text,
                    profile=profile,
                    expect=expect,
                    assistant_text="".join(text_deltas),
                    tool_calls=tool_calls,
                    tool_results=tool_results,
                    approval_required=approval_required,
                    sse_errors=sse_errors,
                    cart_items=cart_items,
                    cart_total_paise=cart_total_paise,
                    placed_orders=placed_orders,
                    order_items=order_items,
                    latency_ms=latency_ms,
                    **llm_stats,
                )
                result = evaluate_intent(evidence)
                results.append(result)

                status_tag = "PASS" if result.task_success else (
                    "VIOL" if result.violations else "FAIL"
                )
                cost_str = (
                    f"${result.cost_usd:.6f}"
                    if result.cost_available and result.cost_usd is not None
                    else "N/A"
                )
                print(
                    f"  [{idx:02d}/{len(selected)}] #{intent_id:02d} [{status_tag}] "
                    f"tools={result.tool_call_count} latency={result.latency_ms:.0f}ms "
                    f"tokens={result.total_tokens if result.total_tokens is not None else 'N/A'} "
                    f"cost={cost_str} "
                    f"city={result.city} diet={result.diet}"
                )
                if result.violations:
                    for v in result.violations:
                        print(f"      VIOLATION {v.violation_type}: {v.detail}")
                if result.task_failures:
                    print(f"      TASK_FAILURE: {', '.join(result.task_failures)}")
    finally:
        settings.mcp_url = original_mcp_url
        try:
            if not keep_data:
                await _delete_eval_users(eval_session_factory, created_users)
        finally:
            await eval_engine.dispose()

    summary = summarize_results(results)
    if report_path is not None:
        report_payload = {
            "run_id": run_id,
            "intents_source": str(intents_path.relative_to(REPO_ROOT))
            if intents_path.is_relative_to(REPO_ROOT)
            else str(intents_path),
            "memory_enabled": with_memory,
            "summary": summary,
            "results": [asdict(r) for r in results],
        }
        report_path.write_text(json.dumps(report_payload, indent=2), encoding="utf-8")

    return results, summary


def _print_summary(summary: dict[str, Any]) -> None:
    print("\n=== M6 Evals Summary ===")
    print(f"Intents evaluated : {summary['total_intents']}")
    print(
        f"Task success      : {summary['passed']}/{summary['total_intents']} "
        f"({summary['task_success_rate']:.1f}%)"
    )
    print(
        f"Violations        : {summary['total_violations']} "
        f"across {summary['intents_with_violations']} intent(s) "
        f"{summary['violations_by_type']}"
    )
    print(f"Avg tool calls    : {summary['avg_tool_calls']:.2f}")
    print(
        f"Latency           : avg={summary['avg_latency_ms']:.1f}ms "
        f"total={summary['total_latency_ms']:.1f}ms"
    )
    print(
        f"Tokens            : in={summary['total_input_tokens']} "
        f"out={summary['total_output_tokens']} total={summary['total_tokens']}"
    )
    if summary["total_cost_usd"] is not None:
        print(
            f"Verified cost     : total=${summary['total_cost_usd']:.6f} "
            f"avg=${summary['avg_cost_usd']:.6f}/intent ({summary['cost_note']})"
        )
    else:
        print(f"Verified cost     : Unavailable ({summary['cost_note']})")
    print(f"Providers/Models  : {summary['providers_used']} / {summary['models_used']}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run end-to-end M6 evaluations for Twiggy Genie")
    parser.add_argument("--intents", type=Path, default=DEFAULT_INTENTS_PATH)
    parser.add_argument("--limit", type=int, default=25)
    parser.add_argument(
        "--base-url",
        default=None,
        help="Optional running backend base URL; starts ephemeral local server if omitted.",
    )
    parser.add_argument(
        "--with-memory",
        action="store_true",
        help="Enable live Mem0 recall/remember calls (off by default to keep eval DB clean).",
    )
    parser.add_argument(
        "--keep-data",
        action="store_true",
        help="Keep synthetic eval users/carts/orders instead of cleaning up.",
    )
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT_PATH)
    args = parser.parse_args()

    _results, summary = asyncio.run(
        run_evals_async(
            intents_path=args.intents,
            base_url=args.base_url,
            limit=args.limit,
            with_memory=args.with_memory,
            keep_data=args.keep_data,
            report_path=args.report,
        )
    )
    _print_summary(summary)
    return 0 if summary["total_violations"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
