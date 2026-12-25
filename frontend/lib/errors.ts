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
