"""Live URL smoke test verifying health, /api/eval/token, and /mcp read tools.

Usage (from backend/):
    uv run python -m scripts.smoke_test --base-url https://your-host.onrender.com
"""

from __future__ import annotations

import argparse
import sys

import httpx

from evals.adversarial_test import EXPECTED_TOOLS, MCPHttpClient


def run_smoke(base_url: str) -> int:
    base = base_url.rstrip("/")

    hz = httpx.get(f"{base}/healthz", timeout=15.0)
    hz.raise_for_status()
    print(f"[OK] GET /healthz -> {hz.json()}")

    ah = httpx.get(f"{base}/api/health", timeout=15.0)
    ah.raise_for_status()
    print(f"[OK] GET /api/health -> {ah.json()}")

    tok_resp = httpx.post(
        f"{base}/api/eval/token",
        json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
        timeout=15.0,
    )
    tok_resp.raise_for_status()
    body = tok_resp.json()
    assert set(body.keys()) == {"token"}, f"Unexpected eval token response keys: {body.keys()}"
    token = body["token"]
    print("[OK] POST /api/eval/token -> {'token': '...'}")

    client = MCPHttpClient(base, token=token)
    try:
        tools = client.list_tools()
        assert tools == EXPECTED_TOOLS, f"Tool mismatch: {sorted(tools)}"
        print(f"[OK] /mcp tools/list -> {len(tools)} tools")

        is_err, menu = client.call_tool("get_menu", {"restaurant_id": "R001"})
        assert not is_err, f"get_menu failed: {menu}"
        print(f"[OK] /mcp get_menu(R001) -> {len(menu.get('dishes', []))} safe dishes")

        is_err, search = client.call_tool(
            "search_restaurants", {"max_price_inr": 350, "limit": 3}
        )
        assert not is_err, f"search_restaurants failed: {search}"
        print(f"[OK] /mcp search_restaurants -> {search.get('total', 0)} matching restaurants")
    finally:
        client.close()

    print("Smoke test PASSED.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke test a running Twiggy Genie backend")
    parser.add_argument("--base-url", default="http://localhost:8000")
    args = parser.parse_args()
    return run_smoke(args.base_url)


if __name__ == "__main__":
    sys.exit(main())
