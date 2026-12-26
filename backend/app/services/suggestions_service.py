"""Dynamic AI suggestion chip generator with cart-state fallback."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import Any, Literal

from langchain_core.messages import HumanMessage, SystemMessage

from app.agent.llm import get_chat_model
from app.core.telemetry import (
    extract_model_name,
    extract_provider_cost,
    extract_token_usage,
    record_llm_usage,
    start_span,
)
from app.guardrails import detect_response_language
from app.schemas.chat import ChatSuggestionsOut, SuggestionMessage

logger = logging.getLogger(__name__)

_SUGGESTION_SYSTEM_PROMPT = (
    "Generate 2 to 4 short, clickable follow-up prompts a food-ordering user might send next. "
    "Rules:\n"
    "- Return ONLY a valid JSON array of strings (e.g. [\"Preview my order\", \"Add a drink\"]).\n"
    "- Each suggestion must be under 42 characters, actionable, and natural.\n"
    "- Match the requested language (English or Roman-script Hinglish, never Devanagari).\n"
    "- No emojis, no numbering, no markdown, no extra text."
)

_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def fallback_suggestions(
    *,
    has_cart_items: bool,
    language: Literal["en", "hinglish"] = "en",
) -> list[str]:
    """Deterministic cart-state fallback suggestions when AI generation fails or times out."""
    if language == "hinglish":
        if has_cart_items:
            return [
                "Preview dikhao",
                "Cart mein kya hai?",
                "Kuch meetha add karo",
                "Cart clear karo",
            ]
        return [
            "300 ke andar spicy batao",
            "Jain options dikhao",
            "Abhi kya accha milega?",
            "Veg dinner suggest karo",
        ]
    if has_cart_items:
        return [
            "Preview my order",
            "What's in my cart?",
            "Add a drink or dessert",
            "Clear my cart",
        ]
    return [
        "Something spicy under ₹300",
        "Show Jain options",
        "What's good right now?",
        "Quick veg dinner",
    ]


def _extract_text(content: Any) -> str:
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


def _parse_suggestions_json(raw: str) -> list[str]:
    cleaned = _CODE_FENCE_RE.sub("", raw.strip()).strip()
    start = cleaned.find("[")
    end = cleaned.rfind("]")
    if start == -1 or end == -1 or end <= start:
        return []
    try:
        parsed = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []

    results: list[str] = []
    seen: set[str] = set()
    for item in parsed:
        if not isinstance(item, str):
            continue
        text = item.strip().strip('"').strip("'")
        if not text or len(text) > 56:
            continue
        norm = text.lower()
        if norm in seen:
            continue
        seen.add(norm)
        results.append(text)
        if len(results) >= 4:
            break
    return results if len(results) >= 2 else []


async def generate_suggestions(
    *,
    messages: list[SuggestionMessage],
    has_cart_items: bool,
    restaurant_name: str | None = None,
    response_language: Literal["en", "hinglish"] | None = None,
    model: Any | None = None,
    timeout_seconds: float = 4.5,
) -> ChatSuggestionsOut:
    """Generate 2-4 contextual follow-up chips, falling back to cart-state suggestions."""
    last_user_text = next(
        (m.content for m in reversed(messages) if m.role == "user"),
        "",
    )
    detected = detect_response_language(last_user_text) if last_user_text else "en"
    lang: Literal["en", "hinglish"] = (
        response_language
        if response_language in ("en", "hinglish")
        else ("hinglish" if detected == "hinglish" else "en")
    )

    if not messages:
        return ChatSuggestionsOut(
            suggestions=fallback_suggestions(has_cart_items=has_cart_items, language=lang),
            source="fallback",
        )

    convo_lines = [
        f"{m.role.title()}: {m.content.strip()[:350]}"
        for m in messages[-6:]
    ]
    cart_summary = (
        "Active cart: has items"
        + (f" from {restaurant_name}" if restaurant_name else "")
        if has_cart_items
        else "Active cart: empty"
    )
    prompt = (
        f"Target language: {'Roman-script Hinglish' if lang == 'hinglish' else 'English'}\n"
        f"{cart_summary}\n\n"
        "Recent conversation:\n"
        + "\n".join(convo_lines)
    )

    started = time.perf_counter()
    with start_span(
        "suggestions.generate",
        **{"suggestions.language": lang, "suggestions.has_cart_items": has_cart_items},
    ) as span:
        try:
            chat_model = (
                model
                if model is not None
                else get_chat_model(streaming=False, max_tokens=160, timeout=4.0)
            )
            response = await asyncio.wait_for(
                chat_model.ainvoke(
                    [
                        SystemMessage(content=_SUGGESTION_SYSTEM_PROMPT),
                        HumanMessage(content=prompt),
                    ]
                ),
                timeout=timeout_seconds,
            )
            duration_ms = (time.perf_counter() - started) * 1000.0
            in_tok, out_tok, tot_tok = extract_token_usage(response)
            model_name = extract_model_name(
                response,
                fallback=str(getattr(chat_model, "model_name", "unknown")),
            )
            record_llm_usage(
                span=span,
                model=model_name,
                purpose="suggestions",
                duration_ms=duration_ms,
                status="ok",
                input_tokens=in_tok,
                output_tokens=out_tok,
                total_tokens=tot_tok,
                provider_cost=extract_provider_cost(response),
            )
            raw_text = _extract_text(getattr(response, "content", ""))
            chips = _parse_suggestions_json(raw_text)
            if chips:
                span.set_attribute("suggestions.source", "ai")
                span.set_attribute("suggestions.count", len(chips))
                return ChatSuggestionsOut(suggestions=chips, source="ai")
            span.set_attribute("suggestions.source", "fallback_parse")
        except Exception as exc:
            duration_ms = (time.perf_counter() - started) * 1000.0
            record_llm_usage(
                span=span,
                model="unknown",
                purpose="suggestions",
                duration_ms=duration_ms,
                status="error",
                error_type=type(exc).__name__,
            )
            span.set_attribute("suggestions.source", "fallback_error")
            logger.warning(
                "Dynamic suggestion generation failed (%s); using cart-state fallback.",
                type(exc).__name__,
            )

    return ChatSuggestionsOut(
        suggestions=fallback_suggestions(has_cart_items=has_cart_items, language=lang),
        source="fallback",
    )
