"use client";

import { useEffect, useMemo, useState } from "react";
import { AlertTriangle, Loader2, RotateCcw } from "lucide-react";
import {
  describeLimitScope,
  formatRetryAfter,
  getStreamErrorCopy,
  parseRetryInfo,
} from "@/lib/errors";
import { cn } from "@/lib/utils";

interface ChatErrorCardProps {
  code?: string;
  message: string;
  requestId?: string;
  /** Raw retry hint from the SSE error event or the REST error envelope. */
  retryInfo?: unknown;
  onRetry?: () => void;
  retrying?: boolean;
}

/**
 * Live countdown for a known retry duration. Keyed by the error identity by the
 * caller so a new error starts a fresh countdown without a state-resetting effect.
 */
function RetryCountdown({
  seconds,
  limit,
}: {
  seconds: number;
  limit: number | null;
}) {
  const [secondsLeft, setSecondsLeft] = useState(() => Math.max(1, Math.ceil(seconds)));

  useEffect(() => {
    if (secondsLeft <= 0) return;
    const timer = window.setTimeout(() => {
      setSecondsLeft((prev) => (prev <= 1 ? 0 : prev - 1));
    }, 1000);
    return () => window.clearTimeout(timer);
  }, [secondsLeft]);

  if (secondsLeft <= 0) {
    return (
      <p aria-live="polite" className="text-[12px] font-mono text-on-surface-variant pl-7">
        You can try again now{limit ? ` · limit ${limit}` : ""}
      </p>
    );
  }

  return (
    <p aria-live="polite" className="text-[12px] font-mono text-on-surface-variant pl-7">
      Try again in {formatRetryAfter(secondsLeft)}
      {limit ? ` · limit ${limit}` : ""}
    </p>
  );
}

/**
 * Error state for a Genie turn.
 *
 * Shows a live countdown only when the backend supplied a real retry duration, and
 * always keeps the user's message, thread, request id, and cart intact so a retry
 * reuses the same idempotency key instead of duplicating cart or order mutations.
 */
export function ChatErrorCard({
  code,
  message,
  requestId,
  retryInfo,
  onRetry,
  retrying = false,
}: ChatErrorCardProps) {
  const info = useMemo(() => parseRetryInfo(retryInfo), [retryInfo]);
  const copy = getStreamErrorCopy(code);
  const scopeNote = describeLimitScope(info.scope);
  const hasKnownRetry = info.retryAfterSeconds !== null;

  return (
    <div
      role="alert"
      className="rounded-2xl border border-error bg-error-container/60 text-on-surface p-3.5 space-y-2 sm:ml-10"
    >
      <div className="flex items-start gap-2.5">
        <AlertTriangle className="w-4 h-4 text-error shrink-0 mt-0.5" />
        <div className="space-y-1 min-w-0">
          <p className="text-[13px] font-semibold leading-5">
            {code ? copy.title : "Genie ran into a problem"}
          </p>
          <p className="text-[12px] text-on-surface-variant leading-5 break-words">
            {message || copy.hint}
          </p>
          {!hasKnownRetry && (
            <p className="text-[12px] text-on-surface-variant leading-5">{copy.hint}</p>
          )}
          {scopeNote && (
            <p className="text-[11px] font-mono text-on-surface-variant">{scopeNote}</p>
          )}
        </div>
      </div>

      {hasKnownRetry && info.retryAfterSeconds !== null && (
        <RetryCountdown
          key={`${requestId ?? ""}-${code ?? ""}-${info.retryAfterSeconds}`}
          seconds={info.retryAfterSeconds}
          limit={info.limit}
        />
      )}

      <div className="flex flex-wrap items-center gap-2 pl-7">
        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            disabled={retrying}
            className={cn(
              "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full border border-border-ink text-[12px] font-semibold cursor-pointer transition-colors",
              retrying
                ? "bg-surface-low text-on-surface-variant opacity-60 cursor-not-allowed"
                : "bg-primary text-on-primary hover:opacity-95",
            )}
          >
            {retrying ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <RotateCcw className="w-3.5 h-3.5" />
            )}
            {retrying ? "Retrying..." : "Redo"}
          </button>
        )}
        {requestId && (
          <span className="text-[10px] font-mono text-on-surface-variant truncate max-w-[220px]">
            request {requestId.slice(0, 8)}
          </span>
        )}
      </div>
    </div>
  );
}
