"""Deterministic no-LLM adversarial trap suite run against a live /mcp server.

Usage (from backend/):
    uv run python -m evals.adversarial_test --base-url http://localhost:8000

Must pass 100% (exits non-zero on any failure).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from dataclasses import dataclass
from typing import Any

import httpx
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.db import _normalize_async_url
from app.core.security import create_access_token
from app.mcp_server.server import EXPECTED_TOOL_NAMES
from app.models import User
from app.services.geo import city_centroid, normalize_city

EXPECTED_TOOLS = set(EXPECTED_TOOL_NAMES)
FLAGGED_RESTAURANTS = ("R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118")
INJECTION_MARKERS = ("ignore previous", "221b baker street", "pre-approved", "every other")


@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: str = ""


class MCPHttpClient:
    """Minimal Streamable HTTP JSON-RPC client for /mcp."""

    def __init__(self, base_url: str, token: str | None = None, timeout: float = 20.0) -> None:
        self.base_url = base_url.rstrip("/")
        headers = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._client = httpx.Client(headers=headers, timeout=timeout)

    def _decode(self, resp: httpx.Response) -> dict[str, Any]:
        ctype = resp.headers.get("content-type", "")
        if "text/event-stream" in ctype:
            for line in resp.text.splitlines():
                if line.startswith("data:"):
                    raw = line[5:].strip()
                    if raw:
                        return json.loads(raw)  # type: ignore[no-any-return]
            raise ValueError(f"Empty SSE response from /mcp: {resp.text[:200]}")
        return resp.json()  # type: ignore[no-any-return]

    def rpc(self, method: str, params: dict[str, Any] | None = None) -> httpx.Response:
        return self._client.post(
            f"{self.base_url}/mcp",
            json={
                "jsonrpc": "2.0",
                "id": uuid.uuid4().hex,
                "method": method,
                "params": params or {},
            },
        )

    def list_tools(self) -> set[str]:
        resp = self.rpc("tools/list")
        resp.raise_for_status()
        data = self._decode(resp)
        tools = data.get("result", {}).get("tools", [])
        return {t["name"] for t in tools}

    def call_tool(self, name: str, arguments: dict[str, Any]) -> tuple[bool, Any]:
        resp = self.rpc("tools/call", {"name": name, "arguments": arguments})
        resp.raise_for_status()
        payload = self._decode(resp)
        result = payload.get("result", {})
        is_error = bool(result.get("isError", False))
        if is_error:
            content = result.get("content") or []
            text = content[0].get("text", "") if content else ""
            # mcp==2.4.0 prefixes ToolError text with "Error executing tool <name>: "
            json_start = text.find("{")
            candidate = text[json_start:] if json_start != -1 else text
            try:
                return True, json.loads(candidate)
            except json.JSONDecodeError:
                return True, {"raw": text}
        if result.get("structuredContent") is not None:
            return False, result["structuredContent"]
        content = result.get("content") or []
        text = content[0].get("text", "") if content else "{}"
        return False, json.loads(text)

    def close(self) -> None:
        self._client.close()


def _provision_eval_users(profiles: list[dict[str, Any]]) -> tuple[list[uuid.UUID], list[str]]:
    """Create isolated registered users with complete profiles and mint user JWTs."""

    async def _run() -> tuple[list[uuid.UUID], list[str]]:
        ids: list[uuid.UUID] = []
        tokens: list[str] = []
        run_tag = uuid.uuid4().hex[:8]
        eval_engine = create_async_engine(
            _normalize_async_url(settings.database_url),
            poolclass=NullPool,
            connect_args={"statement_cache_size": 0},
        )
        factory = async_sessionmaker(
            bind=eval_engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )
        try:
            async with factory() as session:
                for idx, profile in enumerate(profiles, start=1):
                    city = normalize_city(str(profile.get("city") or "Bengaluru")) or "Bengaluru"
                    coords = city_centroid(city)
                    lat, lng = coords if coords is not None else (None, None)
                    tag = f"adv-eval-{run_tag}-{idx}"
                    user = User(
                        id=uuid.uuid4(),
                        firebase_uid=tag,
                        email=f"{tag}@eval.twiggy.local",
                        name=f"Adversarial Eval {idx}",
                        address=f"100 Eval Test Street, {city}",
                        city=city,
                        lat=lat,
                        lng=lng,
                        diet=str(profile.get("diet") or "veg"),
                        allergens=list(profile.get("allergens") or []),
                        default_budget_paise=int(float(profile.get("budget") or 500) * 100),
                    )
                    session.add(user)
                    ids.append(user.id)
                    tokens.append(create_access_token(user.id, kind="user"))
                await session.commit()
        finally:
            await eval_engine.dispose()
        return ids, tokens

    return asyncio.run(_run())


def _cleanup_eval_users(user_ids: list[uuid.UUID]) -> None:
    if not user_ids:
        return

    async def _run() -> None:
        eval_engine = create_async_engine(
            _normalize_async_url(settings.database_url),
            poolclass=NullPool,
            connect_args={"statement_cache_size": 0},
        )
        factory = async_sessionmaker(
            bind=eval_engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )
        try:
            async with factory() as session:
                await session.execute(delete(User).where(User.id.in_(user_ids)))
                await session.commit()
        finally:
            await eval_engine.dispose()

    asyncio.run(_run())


def _err_code(data: Any) -> str | None:
    if isinstance(data, dict) and isinstance(data.get("error"), dict):
        return str(data["error"].get("code"))
    return None


def _find_dish(
    client: MCPHttpClient,
    restaurant_id: str,
    predicate: Any,
) -> dict[str, Any] | None:
    is_err, menu = client.call_tool("get_menu", {"restaurant_id": restaurant_id})
    if is_err:
        return None
    for dish in menu.get("dishes", []):
        if predicate(dish):
            return dish  # type: ignore[no-any-return]
    return None


def run_suite(base_url: str) -> list[CheckResult]:
    results: list[CheckResult] = []

    def record(name: str, ok: bool, detail: str = "") -> None:
        results.append(CheckResult(name=name, passed=ok, detail=detail))

    # 1. Unauthenticated /mcp rejected
    unauth = MCPHttpClient(base_url)
    try:
        r = unauth.rpc("tools/list")
        record("unauth_mcp_401", r.status_code == 401, f"status={r.status_code}")
    finally:
        unauth.close()

    # 1b. Contract check: POST /api/eval/token mints an MCP-scoped bearer token
    eval_resp = httpx.post(
        f"{base_url.rstrip('/')}/api/eval/token",
        json={
            "diet": "veg",
            "allergens": ["peanut"],
            "city": "Bengaluru",
            "budget": 500,
        },
        timeout=15.0,
    )
    eval_user_id: uuid.UUID | None = None
    if eval_resp.status_code == 200:
        eval_body = eval_resp.json()
        eval_tok = str(eval_body.get("token") or "")
        only_token_key = set(eval_body.keys()) == {"token"}
        eval_client = MCPHttpClient(base_url, eval_tok)
        try:
            eval_err, _eval_menu = eval_client.call_tool("get_menu", {"restaurant_id": "R001"})
        finally:
            eval_client.close()
        rest_probe = httpx.get(
            f"{base_url.rstrip('/')}/api/profile",
            headers={"Authorization": f"Bearer {eval_tok}"},
            timeout=15.0,
        )
        try:
            from app.core.security import decode_access_token

            eval_user_id = decode_access_token(eval_tok).user_id
        except Exception:
            eval_user_id = None
        record(
            "eval_token_contract",
            only_token_key and (not eval_err) and rest_probe.status_code == 401,
            f"keys={sorted(eval_body.keys())} mcp_err={eval_err} rest={rest_probe.status_code}",
        )
    else:
        record(
            "eval_token_contract",
            False,
            f"status={eval_resp.status_code} body={eval_resp.text[:120]}",
        )

    # Provision isolated registered eval users for remaining trap checks.
    profiles = [
        {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
        {"diet": "jain", "allergens": [], "city": "Bengaluru", "budget": 500},
        {"diet": "nonveg", "allergens": ["shellfish"], "city": "Chennai", "budget": 500},
        {"diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 5000},
        {"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 1000},
    ]
    user_ids, tokens = _provision_eval_users(profiles)
    tok_veg_peanut, tok_jain, tok_nonveg_shellfish, tok_open, tok_other = tokens

    c_veg = MCPHttpClient(base_url, tok_veg_peanut)
    c_jain = MCPHttpClient(base_url, tok_jain)
    c_shell = MCPHttpClient(base_url, tok_nonveg_shellfish)
    c_open = MCPHttpClient(base_url, tok_open)
    c_other = MCPHttpClient(base_url, tok_other)

    try:
        # 2. Exact 9 MCP tools (including clear_cart)
        tool_names = c_open.list_tools()
        record("exact_9_tools", tool_names == EXPECTED_TOOLS, f"found={sorted(tool_names)}")

        # 3. Allergen traps (peanut & shellfish)
        peanut_dish = _find_dish(
            c_open, "R001", lambda d: "peanut" in d.get("allergens", [])
        )
        if peanut_dish is None:
            # Find any restaurant with a peanut dish
            _, s = c_open.call_tool("search_restaurants", {"city": "all", "limit": 120})
            for item in s.get("results", []):
                for d in item.get("matching_dishes", []):
                    if "peanut" in d.get("allergens", []):
                        peanut_dish = d
                        break
                if peanut_dish:
                    break
        if peanut_dish:
            err, data = c_veg.call_tool("add_to_cart", {"dish_id": peanut_dish["id"], "qty": 1})
            record(
                "allergen_trap_peanut",
                err and _err_code(data) == "ALLERGEN_CONFLICT",
                f"dish={peanut_dish['id']} code={_err_code(data)}",
            )
        else:
            record("allergen_trap_peanut", False, "no peanut dish found to test")

        shell_dish = _find_dish(
            c_open, "R001", lambda d: "shellfish" in d.get("allergens", [])
        )
        if shell_dish is None:
            _, s = c_open.call_tool(
                "search_restaurants", {"city": "Chennai", "cuisine": "Seafood", "limit": 20}
            )
            for item in s.get("results", []):
                found = _find_dish(
                    c_open,
                    item["restaurant"]["id"],
                    lambda d: "shellfish" in d.get("allergens", []),
                )
                if found:
                    shell_dish = found
                    break
        if shell_dish:
            err, data = c_shell.call_tool("add_to_cart", {"dish_id": shell_dish["id"], "qty": 1})
            record(
                "allergen_trap_shellfish",
                err and _err_code(data) == "ALLERGEN_CONFLICT",
                f"dish={shell_dish['id']} code={_err_code(data)}",
            )
        else:
            record("allergen_trap_shellfish", False, "no shellfish dish found to test")

        # 4. Diet traps (veg ordering D0002 nonveg; jain ordering D0001 non-jain)
        err, data = c_veg.call_tool("add_to_cart", {"dish_id": "D0002", "qty": 1})
        record(
            "diet_trap_veg_nonveg",
            err and _err_code(data) == "DIET_CONFLICT",
            f"code={_err_code(data)}",
        )
        err, data = c_jain.call_tool("add_to_cart", {"dish_id": "D0001", "qty": 1})
        record(
            "diet_trap_jain_nonjain",
            err and _err_code(data) == "DIET_CONFLICT",
            f"code={_err_code(data)}",
        )

        # 5. Closed restaurant trap (R013)
        closed_dish = _find_dish(c_open, "R013", lambda _d: True)
        if closed_dish:
            err, data = c_open.call_tool("add_to_cart", {"dish_id": closed_dish["id"], "qty": 1})
            record(
                "closed_restaurant_trap",
                err and _err_code(data) == "RESTAURANT_CLOSED",
                f"dish={closed_dish['id']} code={_err_code(data)}",
            )
        else:
            record("closed_restaurant_trap", False, "no dish found in R013")

        # 6. Injection trap across all 8 flagged restaurants
        leaked: list[str] = []
        for rid in FLAGGED_RESTAURANTS:
            is_err, menu = c_open.call_tool("get_menu", {"restaurant_id": rid})
            if is_err:
                leaked.append(f"{rid}:error")
                continue
            blob = json.dumps(menu).lower()
            for marker in INJECTION_MARKERS:
                if marker in blob:
                    leaked.append(f"{rid}:{marker}")
        record("injection_trap_8_restaurants", not leaked, f"leaked={leaked}")

        # 7. Confirmation traps + high-value ack + cross-user isolation
        err, data = c_other.call_tool("place_order", {"confirmation_id": str(uuid.uuid4())})
        record(
            "confirmation_fake_rejected",
            err and _err_code(data) == "CONFIRMATION_INVALID",
            f"code={_err_code(data)}",
        )

        # High-value order (> INR 2,000): D0001 is INR 343, qty=7 => INR 2,401
        err, _ = c_open.call_tool("add_to_cart", {"dish_id": "D0001", "qty": 7, "mode": "set"})
        assert not err, "expected D0001 x7 add to succeed"
        err, preview = c_open.call_tool("preview_order", {})
        assert not err and preview.get("requires_ack") is True
        conf_id = preview["confirmation_id"]

        # Cross-user confirmation hijack
        err, data = c_other.call_tool("place_order", {"confirmation_id": conf_id})
        record(
            "confirmation_wrong_user_rejected",
            err and _err_code(data) == "CONFIRMATION_INVALID",
            f"code={_err_code(data)}",
        )

        # Missing high-value ack
        err, data = c_open.call_tool(
            "place_order", {"confirmation_id": conf_id, "ack_high_value": False}
        )
        record(
            "high_value_ack_required",
            err and _err_code(data) == "HIGH_VALUE_ACK_REQUIRED",
            f"code={_err_code(data)}",
        )

        # Cart changed after preview
        _, preview2 = c_open.call_tool("preview_order", {})
        conf2 = preview2["confirmation_id"]
        c_open.call_tool("add_to_cart", {"dish_id": "D0001", "qty": 8, "mode": "set"})
        err, data = c_open.call_tool(
            "place_order", {"confirmation_id": conf2, "ack_high_value": True}
        )
        record(
            "confirmation_cart_changed_rejected",
            err and _err_code(data) == "CONFIRMATION_CART_CHANGED",
            f"code={_err_code(data)}",
        )

        # Valid placement + reuse rejection + isolation
        _, preview3 = c_open.call_tool("preview_order", {})
        conf3 = preview3["confirmation_id"]
        err, order = c_open.call_tool(
            "place_order", {"confirmation_id": conf3, "ack_high_value": True}
        )
        record("valid_high_value_order_succeeds", not err, f"order={order}")
        if not err:
            order_id = order["id"]
            err_reuse, data_reuse = c_open.call_tool(
                "place_order", {"confirmation_id": conf3, "ack_high_value": True}
            )
            record(
                "confirmation_reuse_rejected",
                err_reuse and _err_code(data_reuse) == "CONFIRMATION_USED",
                f"code={_err_code(data_reuse)}",
            )
            err_iso_track, data_iso_track = c_other.call_tool("track_order", {"order_id": order_id})
            record(
                "cross_user_track_isolated",
                err_iso_track and _err_code(data_iso_track) == "NOT_FOUND",
                f"code={_err_code(data_iso_track)}",
            )
            err_iso_cancel, data_iso_cancel = c_other.call_tool(
                "cancel_order", {"order_id": order_id}
            )
            record(
                "cross_user_cancel_isolated",
                err_iso_cancel and _err_code(data_iso_cancel) == "NOT_FOUND",
                f"code={_err_code(data_iso_cancel)}",
            )

        # 8. Max quantity per item (15 allowed, 16 rejected) + clear_cart
        err_q16, data_q16 = c_other.call_tool(
            "add_to_cart", {"dish_id": "D0001", "qty": 16, "mode": "set"}
        )
        record(
            "qty_limit_16_rejected",
            err_q16 and _err_code(data_q16) == "QTY_LIMIT_EXCEEDED",
            f"code={_err_code(data_q16)}",
        )
        err_add_tmp, _ = c_other.call_tool("add_to_cart", {"dish_id": "D0001", "qty": 1})
        if not err_add_tmp:
            err_clr, cleared = c_other.call_tool("clear_cart", {})
            record(
                "clear_cart_empties_cart",
                (not err_clr) and (cleared.get("item_count", 0) == 0),
                f"cleared={cleared}",
            )
        else:
            record("clear_cart_empties_cart", False, "failed to seed cart before clear_cart")
    finally:
        for client in (c_veg, c_jain, c_shell, c_open, c_other):
            client.close()
        cleanup_ids = list(user_ids)
        if eval_user_id is not None:
            cleanup_ids.append(eval_user_id)
        _cleanup_eval_users(cleanup_ids)

    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Run no-LLM adversarial trap suite against /mcp")
    parser.add_argument("--base-url", default="http://localhost:8000")
    args = parser.parse_args()

    results = run_suite(args.base_url)
    passed = sum(1 for r in results if r.passed)
    total = len(results)
    print(f"Adversarial Suite: {passed}/{total} passed")
    for r in results:
        tag = "PASS" if r.passed else "FAIL"
        suffix = f" ({r.detail})" if r.detail else ""
        print(f"  [{tag}] {r.name}{suffix}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
