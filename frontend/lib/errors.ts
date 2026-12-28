import type { ErrorEnvelope } from "./types";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown>;

  constructor(
    status: number,
    code: string,
    message: string,
    details: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export function isApiError(err: unknown): err is ApiError {
  return err instanceof ApiError;
}

export function parseErrorEnvelope(
  status: number,
  body: unknown,
  fallbackMessage = "Something went wrong. Please try again.",
): ApiError {
  if (
    body &&
    typeof body === "object" &&
    "error" in body &&
    body.error &&
    typeof body.error === "object"
  ) {
    const env = body as ErrorEnvelope;
    return new ApiError(
      status,
      typeof env.error.code === "string" ? env.error.code : "ERROR",
      typeof env.error.message === "string" ? env.error.message : fallbackMessage,
      env.error.details && typeof env.error.details === "object"
        ? env.error.details
        : {},
    );
  }
  return new ApiError(status, status === 401 ? "UNAUTHORIZED" : "HTTP_ERROR", fallbackMessage);
}

const GUARDRAIL_TITLES: Record<string, string> = {
  ALLERGEN_CONFLICT: "Blocked by allergen safety",
  DIET_CONFLICT: "Blocked by diet lock",
  RESTAURANT_CLOSED: "Restaurant is closed",
  RESTAURANT_OUT_OF_CITY: "Outside your delivery city",
  DISH_UNAVAILABLE: "Dish unavailable",
  CART_RESTAURANT_MISMATCH: "Different kitchen in cart",
  QTY_LIMIT_EXCEEDED: "Quantity limit reached",
  HIGH_VALUE_ACK_REQUIRED: "Confirmation required (> ₹2,000)",
  CONFIRMATION_EXPIRED: "Confirmation expired",
  CONFIRMATION_USED: "Confirmation already used",
  CONFIRMATION_CART_CHANGED: "Cart changed after preview",
  CONFIRMATION_INVALID: "Invalid confirmation ticket",
  ORDER_NOT_CANCELLABLE: "Order can no longer be cancelled",
  UNAUTHORIZED: "Please sign in again",
  PROFILE_INCOMPLETE: "Complete your profile first",
  RATE_LIMITED: "Too many requests",
  CART_EMPTY: "Your cart is empty",
};

export function getErrorTitle(code: string): string {
  return GUARDRAIL_TITLES[code] ?? "Request blocked";
}

/**
 * Machine-readable retry hint parsed from an error envelope or SSE error event.
 * A missing/unknown duration stays `null` — the UI must never invent a countdown.
 */
export interface RetryInfo {
  retryAfterSeconds: number | null;
  limit: number | null;
  windowSeconds: number | null;
  scope: "account" | "ip" | "provider" | null;
}

function asFiniteNumber(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value) && value > 0) return value;
  if (typeof value === "string" && value.trim() !== "") {
    const parsed = Number(value);
    if (Number.isFinite(parsed) && parsed > 0) return parsed;
  }
  return null;
}

function normalizeScope(value: unknown): RetryInfo["scope"] {
  if (value === "account" || value === "ip" || value === "provider") return value;
  return null;
}

export function parseRetryInfo(source: unknown): RetryInfo {
  let record =
    source && typeof source === "object" ? (source as Record<string, unknown>) : {};
  // Accept a full `{ error: { code, message, details } }` envelope as well as its details.
  if (record.error && typeof record.error === "object") {
    const inner = record.error as Record<string, unknown>;
    record = inner.details && typeof inner.details === "object" ? inner.details as Record<string, unknown> : inner;
  }
  const details =
    record.details && typeof record.details === "object"
      ? (record.details as Record<string, unknown>)
      : record;
  const retryRaw =
    details.retry_after_seconds ?? record.retry_after_seconds ?? details.retryAfter ?? null;
  const windowRaw = details.window_seconds ?? record.window_seconds ?? null;
  return {
    retryAfterSeconds: asFiniteNumber(retryRaw),
    limit: asFiniteNumber(details.limit ?? record.limit),
    windowSeconds: asFiniteNumber(windowRaw),
    scope: normalizeScope(details.scope ?? record.scope),
  };
}

/** Human label for which budget was hit, so limits are never blamed on the wrong thing. */
export function describeLimitScope(scope: RetryInfo["scope"]): string | null {
  if (scope === "account") return "This limit applies to your account.";
  if (scope === "ip") return "This limit applies to your network connection.";
  if (scope === "provider") return "This limit comes from our AI provider.";
  return null;
}

export function formatRetryAfter(seconds: number): string {
  const whole = Math.max(1, Math.ceil(seconds));
  if (whole < 60) return `${whole} second${whole === 1 ? "" : "s"}`;
  const minutes = Math.ceil(whole / 60);
  return `${minutes} minute${minutes === 1 ? "" : "s"}`;
}

interface ErrorCopy {
  title: string;
  hint: string;
}

const STREAM_ERROR_COPY: Record<string, ErrorCopy> = {
  RATE_LIMITED: {
    title: "Too many requests",
    hint: "Please wait a moment, then send your message again — your chat and cart are safe.",
  },
  LLM_QUOTA_EXHAUSTED: {
    title: "AI provider quota reached",
    hint: "The AI provider is out of quota right now. Nothing in your cart changed — try again later.",
  },
  SEARCH_LIMIT_REACHED: {
    title: "Search limit reached",
    hint: "Genie already searched the catalog this turn. Ask again to look for something else.",
  },
  PARTIAL_EXECUTION: {
    title: "Action partly completed",
    hint: "An earlier step in this turn already succeeded. Check your cart or orders before retrying.",
  },
  STREAM_ERROR: {
    title: "Connection interrupted",
    hint: "The reply stream stopped early. You can retry without losing your cart or conversation.",
  },
  AGENT_ERROR: {
    title: "Genie could not finish",
    hint: "Something went wrong while answering. You can retry this message safely.",
  },
};

export function getStreamErrorCopy(code: string | undefined): ErrorCopy {
  if (code && STREAM_ERROR_COPY[code]) return STREAM_ERROR_COPY[code];
  return STREAM_ERROR_COPY.AGENT_ERROR;
}

/**
 * TanStack Query retry predicate: never auto-retry rate limits or other 4xx
 * responses (they will not succeed on their own), keep the existing single
 * retry for transient transport failures.
 */
export function shouldRetryQuery(failureCount: number, error: unknown): boolean {
  if (isApiError(error)) {
    if (error.status === 429) return false;
    if (error.status >= 400 && error.status < 500) return false;
  }
  return failureCount < 1;
}
