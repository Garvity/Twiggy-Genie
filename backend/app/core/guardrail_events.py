"""Structured guardrail violation events (logging + metrics + trace attributes).

The pure guardrail functions in `app.guardrails` stay free of logging/metrics; this
module is the single app-layer choke point that turns their verdicts into
observability. Nothing here logs user content — only codes, severity, layer and
timings.
"""

from __future__ import annotations

import logging
import time
from typing import Any

from app.core.telemetry import _record_metric
from app.guardrails.codes import ErrorCode, severity_for_code

logger = logging.getLogger("twiggy.guardrail")

# Layers that can raise a guardrail decision.
LAYER_INPUT = "input"
LAYER_TOOL_INPUT = "tool_input"
LAYER_TOOL_OUTPUT = "tool_output"
LAYER_APPROVAL = "approval"
LAYER_OUTPUT = "output"
LAYER_SERVICE = "service"

def _normalise_code(code: ErrorCode | str) -> str:
    return str(code.value) if isinstance(code, ErrorCode) else str(code)


def record_guardrail_event(
    *,
    layer: str,
    code: ErrorCode | str,
    allowed: bool = False,
    user_id: str | None = None,
    surface: str = "",
    rule: str | None = None,
    latency_ms: float | None = None,
) -> None:
    """Emit one structured guardrail event. Never raises.

    `layer` says where the decision happened (input guard, tool output sanitisation,
    approval validation, service guardrail, ...), `surface` says which API surface the
    user reached (``rest``, ``mcp``, ``agent``).
    """
    try:
        code_str = _normalise_code(code)
        severity = severity_for_code(code_str)
        outcome = "allowed" if allowed else "blocked"

        attrs: dict[str, Any] = {
            "layer": layer,
            "code": code_str,
            "severity": severity.value,
            "outcome": outcome,
            "surface": surface or "unknown",
        }
        if rule:
            attrs["rule"] = rule[:120]

        _record_metric(
            "counter",
            "twiggy.guardrail.events",
            1,
            attrs,
            unit="1",
            description="Guardrail decisions by layer, code, severity and outcome",
        )
        if latency_ms is not None:
            _record_metric(
                "histogram",
                "twiggy.guardrail.duration_ms",
                float(latency_ms),
                {"layer": layer, "outcome": outcome},
                unit="ms",
                description="Guardrail execution latency",
            )

        log = logger.warning if not allowed else logger.info
        log(
            "guardrail event layer=%s code=%s severity=%s outcome=%s surface=%s "
            "user_id=%s rule=%s latency_ms=%.2f",
            layer,
            code_str,
            severity.value,
            outcome,
            attrs["surface"],
            user_id or "-",
            attrs.get("rule", "-"),
            float(latency_ms) if latency_ms is not None else -1.0,
            extra={
                "guardrail_layer": layer,
                "guardrail_code": code_str,
                "guardrail_severity": severity.value,
                "guardrail_outcome": outcome,
                "guardrail_surface": attrs["surface"],
                "guardrail_user_id": user_id,
                "guardrail_latency_ms": latency_ms,
            },
        )
    except Exception:  # pragma: no cover - observability must never break a request
        logger.debug("guardrail event emission failed", exc_info=True)


_PRODUCTION_ENVS = frozenset({"production", "prod"})


def production_config_warnings(cfg: Any | None = None) -> list[str]:
    """Return security warnings for risky production configuration defaults.

    Advisory only: callers log these at startup. Changing either default is a
    deployment/business-policy decision, so this never mutates behaviour.
    """
    try:
        from app.core.config import settings as _settings

        cfg = cfg or _settings
        env = str(getattr(cfg, "app_env", "") or "").strip().lower()
        warnings: list[str] = []
        if env in _PRODUCTION_ENVS:
            if getattr(cfg, "eval_enabled", False):
                warnings.append(
                    "EVAL_ENABLED is true in production: POST /api/eval/token is reachable."
                )
            if not getattr(cfg, "enforce_open_hours", False):
                warnings.append(
                    "ENFORCE_OPEN_HOURS is false: restaurants outside opening hours "
                    "are not blocked."
                )
        return warnings
    except Exception:  # pragma: no cover - advisory only
        return []


class GuardrailTimer:
    """Tiny timing helper for guardrail execution latency."""

    __slots__ = ("_started",)

    def __init__(self) -> None:
        self._started = time.perf_counter()

    @property
    def elapsed_ms(self) -> float:
        return (time.perf_counter() - self._started) * 1000.0
