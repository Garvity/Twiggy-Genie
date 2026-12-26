"use client";

const REQUEST_ID_HEADER = "X-Request-Id";
const TRACEPARENT_HEADER = "traceparent";

function randomHex(byteCount: number): string {
  if (typeof crypto !== "undefined" && typeof crypto.getRandomValues === "function") {
    const bytes = new Uint8Array(byteCount);
    crypto.getRandomValues(bytes);
    return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  }
  let out = "";
  for (let i = 0; i < byteCount; i++) {
    out += Math.floor(Math.random() * 256)
      .toString(16)
      .padStart(2, "0");
  }
  return out;
}

export function createRequestId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID().replace(/-/g, "");
  }
  return randomHex(16);
}

export function createTraceparent(): string {
  const traceId = randomHex(16);
  const spanId = randomHex(8);
  return `00-${traceId}-${spanId}-01`;
}

/**
 * Attach W3C traceparent and X-Request-Id correlation headers to outgoing API requests.
 * Avoids overwriting headers already set by an active browser OpenTelemetry instrumentor.
 */
export function attachCorrelationHeaders(headers: Headers): string {
  const existingReqId = headers.get(REQUEST_ID_HEADER);
  const requestId = existingReqId || createRequestId();
  if (!existingReqId) {
    headers.set(REQUEST_ID_HEADER, requestId);
  }
  if (!headers.has(TRACEPARENT_HEADER)) {
    headers.set(TRACEPARENT_HEADER, createTraceparent());
  }
  return requestId;
}

/**
 * Normalize dynamic Next.js paths into bounded route templates so Logfire RUM
 * groups `/restaurants/R001` and `/restaurants/R002` together without leaking IDs.
 */
export function getNormalizedRouteTemplate(pathname: string): string {
  const clean = (pathname || "/").split("?", 1)[0].split("#", 1)[0] || "/";
  if (/^\/restaurants\/[^/]+/.test(clean)) return "/restaurants/:id";
  if (/^\/orders\/[^/]+/.test(clean)) return "/orders/:id";
  if (/^\/group\/[^/]+/.test(clean)) return "/group/:token";
  return clean;
}
