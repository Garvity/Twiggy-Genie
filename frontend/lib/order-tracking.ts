export const TERMINAL_ORDER_STATUSES: ReadonlySet<string> = new Set([
  "DELIVERED",
  "CANCELLED",
]);

export function isTerminalOrderStatus(status: string | null | undefined): boolean {
  return Boolean(status && TERMINAL_ORDER_STATUSES.has(status));
}

export interface OrderSseEvent {
  event: string;
  data: string;
}

export type OrderStreamFn = (
  path: string,
  options: {
    method: "GET";
    token: string;
    signal: AbortSignal;
    onEvent: (event: OrderSseEvent) => void;
  },
) => Promise<void>;

export interface SubscribeOrderEventsOptions<TOrder extends { status: string }> {
  orderId: string;
  token: string;
  initialStatus?: string | null;
  signal: AbortSignal;
  pollSeconds?: number;
  maxTicks?: number;
  reconnectYieldMs?: number;
  baseRetryMs?: number;
  maxRetryMs?: number;
  streamFn: OrderStreamFn;
  sleepFn?: (ms: number, signal: AbortSignal) => Promise<void>;
  isFatalError?: (err: unknown) => boolean;
  onStatus: (order: TOrder) => void;
  onConnectionChange?: (connected: boolean) => void;
  onFatalError?: (err: unknown) => void;
}

/**
 * Compute bounded exponential backoff delay for transient SSE reconnects.
 */
export function computeReconnectDelayMs(
  consecutiveFailures: number,
  baseRetryMs = 1000,
  maxRetryMs = 15_000,
): number {
  const exp = Math.max(0, consecutiveFailures - 1);
  return Math.min(maxRetryMs, baseRetryMs * 2 ** exp);
}

/**
 * Abort-aware sleep used between SSE slice continuations and error retries.
 */
export function abortableSleep(ms: number, signal: AbortSignal): Promise<void> {
  if (signal.aborted || ms <= 0) return Promise.resolve();
  return new Promise((resolve) => {
    const timer = setTimeout(() => {
      signal.removeEventListener("abort", onAbort);
      resolve();
    }, ms);
    const onAbort = () => {
      clearTimeout(timer);
      resolve();
    };
    signal.addEventListener("abort", onAbort, { once: true });
  });
}

/**
 * Continuously subscribe to GET /api/orders/{id}/events until the order reaches
 * DELIVERED or CANCELLED, or until `signal` is aborted or a fatal error occurs.
 *
 * - Seamlessly opens the next SSE slice when the backend closes after `max_ticks`,
 *   supporting arbitrarily long ETAs and SIM_SPEED values.
 * - Retries transient network/5xx errors indefinitely with bounded exponential backoff.
 * - Stops immediately on terminal statuses or non-retryable auth/not-found errors.
 */
export async function subscribeOrderEvents<TOrder extends { status: string }>(
  options: SubscribeOrderEventsOptions<TOrder>,
): Promise<void> {
  const {
    orderId,
    token,
    initialStatus,
    signal,
    pollSeconds = 2,
    maxTicks = 45,
    reconnectYieldMs = 200,
    baseRetryMs = 1000,
    maxRetryMs = 15_000,
    streamFn,
    sleepFn = abortableSleep,
    isFatalError,
    onStatus,
    onConnectionChange,
    onFatalError,
  } = options;

  if (!orderId || !token || signal.aborted || isTerminalOrderStatus(initialStatus)) {
    onConnectionChange?.(false);
    return;
  }

  let latestStatus: string | null = initialStatus ?? null;
  let lastEmittedKey: string | null = null;
  let consecutiveFailures = 0;
  const path = `/api/orders/${encodeURIComponent(orderId)}/events?poll_seconds=${pollSeconds}&max_ticks=${maxTicks}`;

  while (!signal.aborted && !isTerminalOrderStatus(latestStatus)) {
    let receivedFrameThisAttempt = false;
    onConnectionChange?.(true);

    try {
      await streamFn(path, {
        method: "GET",
        token,
        signal,
        onEvent: (ev) => {
          if (signal.aborted || ev.event !== "status") return;
          try {
            const parsed = JSON.parse(ev.data) as TOrder;
            if (!parsed || typeof parsed.status !== "string") return;
            receivedFrameThisAttempt = true;
            consecutiveFailures = 0;
            latestStatus = parsed.status;
            const eventsLen =
              "events" in parsed && Array.isArray((parsed as { events?: unknown }).events)
                ? (parsed as { events: unknown[] }).events.length
                : 0;
            const emitKey = `${parsed.status}:${eventsLen}`;
            // Suppress duplicate emissions when a rolled-over SSE slice replays the unchanged status.
            if (emitKey !== lastEmittedKey) {
              lastEmittedKey = emitKey;
              onStatus(parsed);
            }
          } catch {
            // Ignore malformed SSE payload frames and keep stream active.
          }
        },
      });

      if (signal.aborted || isTerminalOrderStatus(latestStatus)) {
        break;
      }

      // Clean stream rollover (backend reached max_ticks or proxy closed cleanly).
      // Brief yield avoids tight loops if a server closes immediately without events.
      if (!receivedFrameThisAttempt) {
        consecutiveFailures += 1;
        await sleepFn(computeReconnectDelayMs(consecutiveFailures, baseRetryMs, maxRetryMs), signal);
      } else {
        await sleepFn(reconnectYieldMs, signal);
      }
    } catch (err) {
      if (signal.aborted || isTerminalOrderStatus(latestStatus)) {
        break;
      }
      onConnectionChange?.(false);
      if (isFatalError?.(err)) {
        onFatalError?.(err);
        return;
      }
      consecutiveFailures += 1;
      await sleepFn(computeReconnectDelayMs(consecutiveFailures, baseRetryMs, maxRetryMs), signal);
    }
  }

  onConnectionChange?.(false);
}
