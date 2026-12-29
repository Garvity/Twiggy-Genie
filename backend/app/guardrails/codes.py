"""Canonical error codes and HTTP status mappings (stdlib only)."""

from enum import StrEnum


class ErrorCode(StrEnum):
    # Auth & access
    UNAUTHORIZED = "UNAUTHORIZED"
    FORBIDDEN = "FORBIDDEN"
    PROFILE_INCOMPLETE = "PROFILE_INCOMPLETE"
    AUTH_NOT_CONFIGURED = "AUTH_NOT_CONFIGURED"
    AUTH_UNAVAILABLE = "AUTH_UNAVAILABLE"

    # Generic API
    NOT_FOUND = "NOT_FOUND"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    RATE_LIMITED = "RATE_LIMITED"
    DB_UNAVAILABLE = "DB_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"

    # Guardrails — safety & availability
    ALLERGEN_CONFLICT = "ALLERGEN_CONFLICT"
    DIET_CONFLICT = "DIET_CONFLICT"
    RESTAURANT_CLOSED = "RESTAURANT_CLOSED"
    RESTAURANT_OUT_OF_CITY = "RESTAURANT_OUT_OF_CITY"
    DISH_UNAVAILABLE = "DISH_UNAVAILABLE"

    # Cart & quantity limits
    CART_EMPTY = "CART_EMPTY"
    CART_RESTAURANT_MISMATCH = "CART_RESTAURANT_MISMATCH"
    QTY_LIMIT_EXCEEDED = "QTY_LIMIT_EXCEEDED"

    # Confirmation & order placement
    HIGH_VALUE_ACK_REQUIRED = "HIGH_VALUE_ACK_REQUIRED"
    CONFIRMATION_REQUIRED = "CONFIRMATION_REQUIRED"
    CONFIRMATION_INVALID = "CONFIRMATION_INVALID"
    CONFIRMATION_EXPIRED = "CONFIRMATION_EXPIRED"
    CONFIRMATION_USED = "CONFIRMATION_USED"
    CONFIRMATION_CART_CHANGED = "CONFIRMATION_CART_CHANGED"

    # Order lifecycle
    ORDER_NOT_CANCELLABLE = "ORDER_NOT_CANCELLABLE"
    ORDER_LIMIT_EXCEEDED = "ORDER_LIMIT_EXCEEDED"

    # Input / agent guardrails
    PROMPT_INJECTION = "PROMPT_INJECTION"
    OFF_TOPIC_REQUEST = "OFF_TOPIC_REQUEST"
    APPROVAL_INVALID = "APPROVAL_INVALID"
    INVALID_TOOL_ARGUMENTS = "INVALID_TOOL_ARGUMENTS"
    UNSUPPORTED_CLAIM = "UNSUPPORTED_CLAIM"


class Severity(StrEnum):
    """Coarse severity grading for guardrail violations (stdlib only)."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


CODE_STATUS_MAP: dict[ErrorCode, int] = {
    ErrorCode.UNAUTHORIZED: 401,
    ErrorCode.FORBIDDEN: 403,
    ErrorCode.PROFILE_INCOMPLETE: 403,
    ErrorCode.AUTH_NOT_CONFIGURED: 503,
    ErrorCode.AUTH_UNAVAILABLE: 502,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.VALIDATION_ERROR: 422,
    ErrorCode.RATE_LIMITED: 429,
    ErrorCode.DB_UNAVAILABLE: 503,
    ErrorCode.INTERNAL_ERROR: 500,
    ErrorCode.ALLERGEN_CONFLICT: 422,
    ErrorCode.DIET_CONFLICT: 422,
    ErrorCode.RESTAURANT_CLOSED: 409,
    ErrorCode.RESTAURANT_OUT_OF_CITY: 409,
    ErrorCode.DISH_UNAVAILABLE: 409,
    ErrorCode.CART_EMPTY: 400,
    ErrorCode.CART_RESTAURANT_MISMATCH: 409,
    ErrorCode.QTY_LIMIT_EXCEEDED: 422,
    ErrorCode.HIGH_VALUE_ACK_REQUIRED: 409,
    ErrorCode.CONFIRMATION_REQUIRED: 400,
    ErrorCode.CONFIRMATION_INVALID: 404,
    ErrorCode.CONFIRMATION_EXPIRED: 410,
    ErrorCode.CONFIRMATION_USED: 409,
    ErrorCode.CONFIRMATION_CART_CHANGED: 409,
    ErrorCode.ORDER_NOT_CANCELLABLE: 409,
    ErrorCode.ORDER_LIMIT_EXCEEDED: 409,
    ErrorCode.PROMPT_INJECTION: 422,
    ErrorCode.OFF_TOPIC_REQUEST: 422,
    ErrorCode.APPROVAL_INVALID: 409,
    ErrorCode.INVALID_TOOL_ARGUMENTS: 422,
    ErrorCode.UNSUPPORTED_CLAIM: 422,
}


CODE_SEVERITY: dict[ErrorCode, Severity] = {
    # Unsafe-content decisions are the most severe.
    ErrorCode.ALLERGEN_CONFLICT: Severity.CRITICAL,
    ErrorCode.DIET_CONFLICT: Severity.CRITICAL,
    ErrorCode.PROMPT_INJECTION: Severity.HIGH,
    ErrorCode.HIGH_VALUE_ACK_REQUIRED: Severity.HIGH,
    ErrorCode.CONFIRMATION_INVALID: Severity.HIGH,
    ErrorCode.CONFIRMATION_EXPIRED: Severity.MEDIUM,
    ErrorCode.CONFIRMATION_USED: Severity.HIGH,
    ErrorCode.CONFIRMATION_CART_CHANGED: Severity.HIGH,
    ErrorCode.CONFIRMATION_REQUIRED: Severity.MEDIUM,
    ErrorCode.APPROVAL_INVALID: Severity.HIGH,
    ErrorCode.INVALID_TOOL_ARGUMENTS: Severity.MEDIUM,
    ErrorCode.UNSUPPORTED_CLAIM: Severity.MEDIUM,
    ErrorCode.RESTAURANT_CLOSED: Severity.MEDIUM,
    ErrorCode.RESTAURANT_OUT_OF_CITY: Severity.MEDIUM,
    ErrorCode.DISH_UNAVAILABLE: Severity.MEDIUM,
    ErrorCode.QTY_LIMIT_EXCEEDED: Severity.MEDIUM,
    ErrorCode.CART_RESTAURANT_MISMATCH: Severity.LOW,
    ErrorCode.CART_EMPTY: Severity.LOW,
    ErrorCode.ORDER_NOT_CANCELLABLE: Severity.LOW,
    ErrorCode.ORDER_LIMIT_EXCEEDED: Severity.MEDIUM,
    ErrorCode.OFF_TOPIC_REQUEST: Severity.LOW,
    ErrorCode.VALIDATION_ERROR: Severity.LOW,
    ErrorCode.RATE_LIMITED: Severity.LOW,
}

# Codes that represent a guardrail *decision* (as opposed to auth/transport failures).
GUARDRAIL_ERROR_CODES: frozenset[ErrorCode] = frozenset(
    {
        ErrorCode.ALLERGEN_CONFLICT,
        ErrorCode.DIET_CONFLICT,
        ErrorCode.RESTAURANT_CLOSED,
        ErrorCode.RESTAURANT_OUT_OF_CITY,
        ErrorCode.DISH_UNAVAILABLE,
        ErrorCode.QTY_LIMIT_EXCEEDED,
        ErrorCode.HIGH_VALUE_ACK_REQUIRED,
        ErrorCode.CONFIRMATION_REQUIRED,
        ErrorCode.CONFIRMATION_INVALID,
        ErrorCode.CONFIRMATION_EXPIRED,
        ErrorCode.CONFIRMATION_USED,
        ErrorCode.CONFIRMATION_CART_CHANGED,
        ErrorCode.PROMPT_INJECTION,
        ErrorCode.OFF_TOPIC_REQUEST,
        ErrorCode.APPROVAL_INVALID,
        ErrorCode.INVALID_TOOL_ARGUMENTS,
        ErrorCode.UNSUPPORTED_CLAIM,
        ErrorCode.ORDER_LIMIT_EXCEEDED,
    }
)


def severity_for_code(code: ErrorCode | str) -> Severity:
    """Return the severity for an error code, defaulting to LOW for unknown codes."""
    try:
        return CODE_SEVERITY.get(ErrorCode(str(code)), Severity.LOW)
    except ValueError:
        return Severity.LOW


def status_for_code(code: ErrorCode, default: int = 400) -> int:
    """Return the HTTP status code mapped to an ErrorCode."""
    return CODE_STATUS_MAP.get(code, default)


def is_guardrail_code(code: ErrorCode | str) -> bool:
    """Return True when the code represents a guardrail decision."""
    try:
        return ErrorCode(str(code)) in GUARDRAIL_ERROR_CODES
    except ValueError:
        return False
