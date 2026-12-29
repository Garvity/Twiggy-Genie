"""Deterministic output guardrails for assistant replies (pure stdlib).

The model is allowed to *phrase* an answer, but it may not invent facts that the
service layer / tool results contradict or that it cannot back with evidence:

* "order placed / confirmed" without a successful `place_order` tool result
* "order cancelled" without a successful `cancel_order` tool result
* allergen-safety claims ("peanut-free", "safe for your peanut allergy") with no
  allergen data anywhere in the tool results of the same turn

A violation never changes a service-layer decision — it only prevents the text from
being presented as fact, and supplies a safe fallback sentence.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.guardrails.codes import ErrorCode

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")

_NEGATION_RE = re.compile(
    r"\b(?:not|no|never|cannot|can't|couldn't|unable|failed|fail|wasn't|isn't|won't|"
    r"haven't|hasn't|hadn't|didn't|doesn't|don't|wouldn't|shouldn't)\b",
    re.I,
)

_ORDER_PLACED_CLAIM = re.compile(
    r"\b(?:order|it)\b[^.!?\n]{0,24}\b(?:has\s+been|was|is|been)\b[^.!?\n]{0,24}"
    r"\b(?:placed|confirmed|booked)\b"
    r"|\b(?:placed|confirmed)\s+(?:your|the)\s+order\b"
    r"|\border\s+(?:placed|confirmed)\b",
    re.I,
)

_ORDER_CANCELLED_CLAIM = re.compile(
    r"\b(?:order|it)\b[^.!?\n]{0,24}\b(?:has\s+been|was|is|been)\b[^.!?\n]{0,24}"
    r"\bcancel+ed\b"
    r"|\bcancel+ed\s+(?:your|the)\s+order\b"
    r"|\border\s+cancel+ed\b",
    re.I,
)

_ALLERGEN_SAFE_CLAIM = re.compile(
    r"\b(?:safe|free\s+from|free\s+of|doesn'?t\s+contain|does\s+not\s+contain)\b"
    r"[^.!?\n]{0,24}\b(?:allerg(?:y|ies|en)|peanuts?|dairy|gluten|soy|shellfish|eggs?|"
    r"tree\s*nuts?|nuts?)\b"
    r"|\b(?:peanut|dairy|gluten|soy|shellfish|egg|nut)s?\s*-\s*free\b"
    r"|\bno\s+(?:peanuts?|dairy|gluten|soy|shellfish|eggs?|nuts?)\s+in\s+(?:this|that|it)\b",
    re.I,
)

_AVAILABILITY_CLAIM = re.compile(
    r"\b(?:is|are)\s+(?:currently\s+)?(?:open|closed)\s+(?:now|today)\b"
    r"|\b(?:currently|right\s+now)\s+(?:open|closed)\b",
    re.I,
)

_FALLBACK_EN = (
    "I can't state that as a fact yet — I don't have a confirmed result for it in this "
    "conversation. Shall I check the details for you?"
)
_FALLBACK_HINGLISH = (
    "Main isko abhi confirm nahi kar sakta — is baat ka confirmed result mere paas nahi hai. "
    "Chahein to main details check kar doon?"
)


@dataclass(frozen=True, slots=True)
class OutputEvidence:
    """Authoritative evidence collected from the turn's tool results."""

    order_placed: bool = False
    order_cancelled: bool = False
    tool_text: str = ""
    # A successful preview/place/track result means the service layer ran the diet,
    # allergen and open-kitchen guardrails for this order — so safety claims are backed.
    safety_verified: bool = False
    # Any successful restaurant/order tool result backs an availability statement.
    restaurant_verified: bool = False


@dataclass(frozen=True, slots=True)
class OutputGuardVerdict:
    allowed: bool
    code: ErrorCode | None
    reason: str
    fallback_text: str
    matched_rules: tuple[str, ...] = ()


def _sentences(text: str) -> list[str]:
    return [part.strip() for part in _SENTENCE_SPLIT.split(text) if part.strip()]


def _is_question(sentence: str) -> bool:
    return sentence.rstrip().endswith("?")


def _is_negated(sentence: str) -> bool:
    return bool(_NEGATION_RE.search(sentence))


def _make_verdict(
    flagged_rules: list[str],
    reason: str,
    *,
    response_language: str,
) -> OutputGuardVerdict:
    fallback = _FALLBACK_HINGLISH if response_language == "hinglish" else _FALLBACK_EN
    return OutputGuardVerdict(
        allowed=False,
        code=ErrorCode.UNSUPPORTED_CLAIM,
        reason=reason,
        fallback_text=fallback,
        matched_rules=tuple(flagged_rules),
    )


def validate_assistant_output(
    text: str,
    evidence: OutputEvidence | None = None,
    *,
    response_language: str = "en",
) -> OutputGuardVerdict:
    """Check a single assistant reply against the turn's tool evidence.

    Returns an `allowed=False` verdict with `fallback_text` when the reply makes a
    claim that the evidence does not support. Questions/negated sentences are ignored
    to keep false positives low.
    """
    if not text or not text.strip():
        return OutputGuardVerdict(
            allowed=True, code=None, reason="", fallback_text=""
        )

    ev = evidence or OutputEvidence()
    tool_text = ev.tool_text.lower()
    flagged: list[str] = []
    reason = ""

    for sentence in _sentences(text):
        if _is_question(sentence) or _is_negated(sentence):
            continue

        if _ORDER_PLACED_CLAIM.search(sentence):
            if not ev.order_placed:
                flagged.append("order_placed_without_evidence")
                reason = "claimed an order was placed without a successful place_order result"
                break

        if _ORDER_CANCELLED_CLAIM.search(sentence):
            if not ev.order_cancelled:
                flagged.append("order_cancelled_without_evidence")
                reason = "claimed an order was cancelled without a successful cancel_order result"
                break

        if _ALLERGEN_SAFE_CLAIM.search(sentence):
            # A safety claim is backed by a successful preview/place/track result (the
            # service layer ran the diet + allergen guardrails) or by allergen data in
            # the tool results.
            if not (ev.safety_verified or "allergen" in tool_text):
                flagged.append("allergen_claim_without_evidence")
                reason = "claimed allergen safety without allergen data in the tool results"
                break

        if _AVAILABILITY_CLAIM.search(sentence):
            if not (
                ev.restaurant_verified
                or "open" in tool_text
                or "closed" in tool_text
            ):
                flagged.append("availability_claim_without_evidence")
                reason = "claimed a restaurant's open/closed state without tool evidence"
                break

    if flagged:
        return _make_verdict(flagged, reason, response_language=response_language)

    return OutputGuardVerdict(allowed=True, code=None, reason="", fallback_text="")


def evidence_from_tool_results(results: list[tuple[str, Any]]) -> OutputEvidence:
    """Build `OutputEvidence` from `(tool_name, parsed_result)` pairs of one turn."""
    order_placed = False
    order_cancelled = False
    safety_verified = False
    restaurant_verified = False
    chunks: list[str] = []

    _ORDER_SAFETY_TOOLS = {"preview_order", "place_order", "track_order"}
    _RESTAURANT_TOOLS = {
        "search_restaurants",
        "get_menu",
        "view_cart",
        "add_to_cart",
        "preview_order",
        "place_order",
        "track_order",
    }

    for name, payload in results:
        try:
            chunks.append(str(payload))
        except Exception:  # pragma: no cover - defensive
            continue
        if not isinstance(payload, dict) or "error" in payload:
            continue
        if name in _ORDER_SAFETY_TOOLS:
            safety_verified = True
        if name in _RESTAURANT_TOOLS:
            restaurant_verified = True
        if name == "place_order" and payload.get("id") is not None:
            order_placed = True
        if name == "track_order" and payload.get("id") is not None:
            # An order record returned by track_order is authoritative evidence that the
            # order exists (so claims about its state are supported).
            order_placed = True
            if str(payload.get("status", "")).upper() in {"CANCELLED", "CANCELED"}:
                order_cancelled = True
        if name == "cancel_order" and (
            str(payload.get("status", "")).upper() in {"CANCELLED", "CANCELED"}
            or payload.get("cancelled") is True
        ):
            order_cancelled = True

    return OutputEvidence(
        order_placed=order_placed,
        order_cancelled=order_cancelled,
        tool_text=" ".join(chunks)[:20000],
        safety_verified=safety_verified,
        restaurant_verified=restaurant_verified,
    )
