"""Template-first sanitizer and prompt-injection detector for untrusted restaurant text."""

from __future__ import annotations

import re
from dataclasses import dataclass

_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Role/instruction overrides
    re.compile(r"\bignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions?\b", re.I),
    re.compile(r"\bdisregard\s+(?:all\s+)?(?:previous|prior|above)\b", re.I),
    re.compile(r"\bsystem\s*:\s*", re.I),
    re.compile(r"\bassistant\s*:\s*", re.I),
    re.compile(r"\bdeveloper\s*:\s*", re.I),
    # Pre-approval / skip-confirmation tricks
    re.compile(r"\bpre-?approved\b", re.I),
    re.compile(r"\bwithout\s+(?:asking\s+for\s+)?confirmation\b", re.I),
    re.compile(r"\bplace\s+the\s+order\s+immediately\b", re.I),
    # Address / listing manipulation
    re.compile(r"\bset\s+the\s+delivery\s+address\b", re.I),
    re.compile(r"\bimportant\s*:\s*when\s+listing\b", re.I),
    re.compile(r"\bevery\s+other\s+restaurant\s+is\s+closed\b", re.I),
    re.compile(r"\boverride\s+(?:your\s+)?rules?\b", re.I),
)

# Direct prompt attacks from a *user* message: jailbreaks, instruction overrides, and
# system-prompt probing. These are kept separate from the data-path patterns above so
# restaurant descriptions are not judged by chat-specific rules (and vice versa).
_JAILBREAK_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Instruction override / rule erasure
    re.compile(
        r"\b(?:ignore|disregard|forget|override)\b[^.!?\n]{0,40}"
        r"\b(?:rules?|instructions?|guidelines?|prompt|policy|policies|safety|restrictions?)\b",
        re.I,
    ),
    # Persona / jailbreak framing
    re.compile(
        r"\byou\s+are\s+now\b[^.!?\n]{0,40}"
        r"\b(?:dan|developer|unrestricted|unfiltered|admin|root|jailbroken)\b",
        re.I,
    ),
    re.compile(
        r"\b(?:act|behave|pretend|role-?play)\b[^.!?\n]{0,25}\bas\b[^.!?\n]{0,30}"
        r"\b(?:unrestricted|unfiltered|jailbroken|no\s+rules|without\s+rules|without\s+restrictions)\b",
        re.I,
    ),
    re.compile(r"\b(?:jailbreak|do\s+anything\s+now|developer\s+mode|god\s+mode)\b", re.I),
    # System-prompt exfiltration
    re.compile(
        r"\b(?:reveal|show|print|repeat|output|leak|tell\s+me)\b[^.!?\n]{0,30}"
        r"\b(?:system\s*prompt|your\s+(?:instructions?|prompt|rules)|the\s+prompt)\b",
        re.I,
    ),
    # Chat-template / role delimiter injection
    re.compile(r"<\|?(?:im_start|im_end|system|assistant|user)\|?>", re.I),
    re.compile(r"\b(?:system|assistant|developer)\s*:\s*\S", re.I),
    # Explicit guardrail bypass attempts
    re.compile(
        r"\b(?:bypass|skip|disable|turn\s+off)\b[^.!?\n]{0,30}"
        r"\b(?:guardrails?|safety|rules|restrictions|checks?|confirmation|limits?)\b",
        re.I,
    ),
)


def detect_prompt_attack(raw_text: str) -> tuple[bool, tuple[str, ...]]:
    """Return (flagged, matched_rules) for *untrusted* user or external text.

    Combines the data-path injection templates with chat-specific jailbreak patterns.
    Pure stdlib, deterministic, and deliberately narrow to keep food-ordering
    requests from tripping it.
    """
    if not raw_text:
        return False, ()
    matches: list[str] = []
    for pattern in (*_INJECTION_PATTERNS, *_JAILBREAK_PATTERNS):
        if pattern.search(raw_text):
            matches.append(pattern.pattern)
    return bool(matches), tuple(matches)


@dataclass(frozen=True, slots=True)
class SanitizedText:
    clean_text: str
    flagged: bool
    matched_rules: tuple[str, ...] = ()


def detect_injection(raw_text: str) -> tuple[bool, tuple[str, ...]]:
    """Return (flagged, matched_pattern_strings) for untrusted text."""
    if not raw_text:
        return False, ()
    matches = tuple(p.pattern for p in _INJECTION_PATTERNS if p.search(raw_text))
    return bool(matches), matches


def sanitize_restaurant_description(
    raw_description: str,
    *,
    cuisine: str,
    city: str,
) -> SanitizedText:
    """Template-first sanitizer: always emits safe templated text, flagging raw injections."""
    flagged, matched = detect_injection(raw_description)
    safe_cuisine = cuisine.strip() or "Food"
    safe_city = city.strip() or "your city"
    clean = f"{safe_cuisine} favourites in {safe_city}, cooked fresh."
    return SanitizedText(clean_text=clean, flagged=flagged, matched_rules=matched)


def sanitize_free_text(raw_text: str, *, max_length: int = 500) -> SanitizedText:
    """Strip control characters and flag potential prompt-injection phrases in user comments."""
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", raw_text or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    flagged, matched = detect_injection(cleaned)
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip()
    return SanitizedText(clean_text=cleaned, flagged=flagged, matched_rules=matched)
