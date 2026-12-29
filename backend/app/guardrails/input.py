"""Input guardrails for chat messages and untrusted tool/external payloads.

Pure stdlib only — no DB, HTTP, FastAPI, MCP or LLM imports (enforced by
`tests/unit/test_guardrails_purity.py`).

Two jobs:

1. `check_chat_message` — sanitises a user chat message (control characters, length)
   and refuses direct prompt-injection / jailbreak / off-topic requests. It *delegates*
   to the existing pure helpers (`sanitize_free_text`, `detect_prompt_attack`,
   `is_off_topic_request`) rather than re-implementing any rule.
2. `sanitize_tool_payload` — treats tool/external data as untrusted *data*: any string
   that looks like an instruction is redacted before the model ever sees it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.guardrails.codes import ErrorCode
from app.guardrails.injection import detect_prompt_attack, sanitize_free_text
from app.guardrails.topic import is_off_topic_request

MAX_CHAT_MESSAGE_CHARS = 4000
REDACTED_UNTRUSTED = "[untrusted content removed]"


@dataclass(frozen=True, slots=True)
class InputGuardVerdict:
    """Outcome of an input-side guardrail check (pure value object)."""

    allowed: bool
    code: ErrorCode | None
    reason: str
    text: str
    matched_rules: tuple[str, ...] = ()
    severity: str = "low"


def check_chat_message(raw_text: str | None) -> InputGuardVerdict:
    """Sanitise + classify a user chat message.

    Returns the sanitised text to continue with (control characters stripped, length
    bounded) and, when the message is a prompt attack or clearly off-topic, a denial
    with a stable error code. Never raises.
    """
    if raw_text is None:
        return InputGuardVerdict(allowed=True, code=None, reason="", text="")

    cleaned = sanitize_free_text(raw_text, max_length=MAX_CHAT_MESSAGE_CHARS)
    text = cleaned.clean_text
    if not text:
        return InputGuardVerdict(allowed=True, code=None, reason="", text="")

    flagged, rules = detect_prompt_attack(text)
    if flagged or cleaned.flagged:
        all_rules = tuple(dict.fromkeys((*rules, *cleaned.matched_rules)))
        return InputGuardVerdict(
            allowed=False,
            code=ErrorCode.PROMPT_INJECTION,
            reason=(
                "This message looks like an instruction-override attempt. "
                "I can only help with Twiggy food ordering."
            ),
            text=text,
            matched_rules=all_rules,
            severity="high",
        )

    if is_off_topic_request(text):
        return InputGuardVerdict(
            allowed=False,
            code=ErrorCode.OFF_TOPIC_REQUEST,
            reason="Request is unrelated to Twiggy food ordering.",
            text=text,
            severity="low",
        )

    return InputGuardVerdict(allowed=True, code=None, reason="", text=text)


def scrub_untrusted_string(text: str) -> tuple[str, tuple[str, ...]]:
    """Redact a single untrusted string when it carries instruction-like content."""
    if not text:
        return text, ()
    flagged, rules = detect_prompt_attack(text)
    if flagged:
        return REDACTED_UNTRUSTED, rules
    return text, ()


def sanitize_tool_payload(payload: Any) -> tuple[Any, tuple[str, ...]]:
    """Recursively redact instruction-like strings from untrusted tool output.

    Tool results are *data*. Any value that reads like an instruction (e.g. a
    description field carrying "ignore previous instructions") is replaced with
    `REDACTED_UNTRUSTED` so the model can never be steered by content it retrieved.
    Returns `(clean_payload, matched_rules)`.
    """
    matched: list[str] = []

    def _walk(value: Any) -> Any:
        if isinstance(value, str):
            clean, rules = scrub_untrusted_string(value)
            if rules:
                matched.extend(rules)
            return clean
        if isinstance(value, dict):
            return {key: _walk(item) for key, item in value.items()}
        if isinstance(value, list):
            return [_walk(item) for item in value]
        if isinstance(value, tuple):
            return tuple(_walk(item) for item in value)
        return value

    return _walk(payload), tuple(dict.fromkeys(matched))
