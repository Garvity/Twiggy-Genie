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
