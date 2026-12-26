"""Unit tests for dynamic AI suggestion chips and cart-state fallback."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app.main import app
from app.schemas.chat import SuggestionMessage
from app.services.suggestions_service import fallback_suggestions, generate_suggestions


class _StubSuggestionModel:
    def __init__(
        self,
        reply: str | None = None,
        *,
        error: bool = False,
        delay: float = 0.0,
    ) -> None:
        self._reply = reply
        self._error = error
        self._delay = delay

    async def ainvoke(self, _messages: list[Any]) -> AIMessage:
        if self._delay:
            await asyncio.sleep(self._delay)
        if self._error:
            raise RuntimeError("LLM down")
        return AIMessage(content=self._reply or "")


async def test_generate_suggestions_uses_ai_output() -> None:
    model = _StubSuggestionModel(
        reply='```json\n["Add garlic naan", "Make it spicier", "Preview my order"]\n```'
    )
    out = await generate_suggestions(
        messages=[
            SuggestionMessage(role="user", content="Suggest spicy paneer"),
            SuggestionMessage(role="assistant", content="Try Paneer Tikka from Spice Hub!"),
        ],
        has_cart_items=True,
        restaurant_name="Spice Hub",
        model=model,
    )
    assert out.source == "ai"
    assert out.suggestions == ["Add garlic naan", "Make it spicier", "Preview my order"]


async def test_generate_suggestions_falls_back_on_error_timeout_and_bad_json() -> None:
    msgs = [
        SuggestionMessage(role="user", content="Show me dinner"),
        SuggestionMessage(role="assistant", content="Here are dinner options."),
    ]
    err_out = await generate_suggestions(
        messages=msgs,
        has_cart_items=True,
        model=_StubSuggestionModel(error=True),
    )
    assert err_out.source == "fallback"
    assert err_out.suggestions == fallback_suggestions(has_cart_items=True, language="en")

    bad_out = await generate_suggestions(
        messages=msgs,
        has_cart_items=False,
        model=_StubSuggestionModel(reply="not valid json"),
    )
    assert bad_out.source == "fallback"
    assert bad_out.suggestions == fallback_suggestions(has_cart_items=False, language="en")

    slow_out = await generate_suggestions(
        messages=[
            SuggestionMessage(role="user", content="300 ke andar spicy kuch batao"),
            SuggestionMessage(role="assistant", content="Yeh rahe options!"),
        ],
        has_cart_items=False,
        model=_StubSuggestionModel(reply='["a", "b"]', delay=0.5),
        timeout_seconds=0.05,
    )
    assert slow_out.source == "fallback"
    assert slow_out.suggestions == fallback_suggestions(has_cart_items=False, language="hinglish")


def test_suggestions_route_requires_auth() -> None:
    client = TestClient(app)
    res = client.post("/api/chat/suggestions", json={"messages": [], "has_cart_items": False})
    assert res.status_code == 401
