"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { ArrowRight, Bike, CheckCircle2, Radio, XCircle } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { isApiError } from "@/lib/errors";
import { formatRupees } from "@/lib/money";
import {
  isTerminalOrderStatus,
  subscribeOrderEvents,
} from "@/lib/order-tracking";
import { streamSse } from "@/lib/sse";
import type { OrderOut } from "@/lib/types";
import { cn } from "@/lib/utils";

const ORDER_STEPS = [
  { key: "PLACED", label: "Placed" },
  { key: "ACCEPTED", label: "Accepted" },
  { key: "PREPARING", label: "Preparing" },
  { key: "OUT_FOR_DELIVERY", label: "On the way" },
  { key: "DELIVERED", label: "Delivered" },
] as const;

interface LiveOrderTrackerProps {
  orderId: string;
  token: string | null;
  restaurantName?: string;
  initialStatus?: string;
  totalInr?: number;
  etaMinutes?: number;
  onStatusChange?: (nextStatus: string, nextEta?: number) => void;
}

export function LiveOrderTracker({
  orderId,
  token,
  restaurantName,
  initialStatus = "PLACED",
  totalInr,
  etaMinutes,
  onStatusChange,
}: LiveOrderTrackerProps) {
  const queryClient = useQueryClient();
  const [status, setStatus] = useState(initialStatus);
  const [eta, setEta] = useState<number | undefined>(etaMinutes);
  const [live, setLive] = useState(false);

  const onStatusChangeRef = useRef(onStatusChange);
  const statusRef = useRef(initialStatus);
  useEffect(() => {
    onStatusChangeRef.current = onStatusChange;
  }, [onStatusChange]);

  const isTerminal = isTerminalOrderStatus(status);

  useEffect(() => {
    if (!token || !orderId || isTerminalOrderStatus(statusRef.current)) return;
    const controller = new AbortController();

    void subscribeOrderEvents<OrderOut>({
      orderId,
      token,
      initialStatus: statusRef.current,
      signal: controller.signal,
      pollSeconds: 2,
      maxTicks: 45,
      streamFn: streamSse,
      isFatalError: (err) => isApiError(err) && (err.status === 401 || err.status === 403 || err.status === 404),
      onConnectionChange: (connected) => {
        if (!controller.signal.aborted) {
          setLive(connected);
        }
      },
      onStatus: (parsed) => {
        statusRef.current = parsed.status;
        setStatus(parsed.status);
        setEta(parsed.eta_minutes);
        onStatusChangeRef.current?.(parsed.status, parsed.eta_minutes);
        void queryClient.invalidateQueries({ queryKey: ["orders"] });
      },
    });

    return () => {
      controller.abort();
    };
  }, [orderId, token, queryClient]);

  const cancelled = status === "CANCELLED";
  const currentIdx = ORDER_STEPS.findIndex((s) => s.key === status);

  return (
    <div
      data-testid="chat-live-order-tracker"
      className="rounded-2xl bg-surface-lowest border-2 border-border-ink paper-card p-4 space-y-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-outline-variant">
        <div className="flex items-center gap-2 min-w-0">
          {cancelled ? (
            <XCircle className="w-4 h-4 text-error shrink-0" />
          ) : status === "DELIVERED" ? (
            <CheckCircle2 className="w-4 h-4 text-secondary shrink-0" />
          ) : (
            <Bike className="w-4 h-4 text-primary shrink-0" />
          )}
          <span className="font-semibold text-[14px] truncate">
            Live Order · {restaurantName ?? "Twiggy Kitchen"}
          </span>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          {live && !isTerminal && (
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-secondary-container text-on-secondary-container border border-secondary text-[11px] font-semibold">
              <Radio className="w-3 h-3 animate-pulse" />
              Live
            </span>
          )}
          <span
            className={cn(
              "px-2.5 py-0.5 rounded-full border text-[11px] font-bold uppercase tracking-wide",
              cancelled
                ? "bg-error-container text-on-error-container border-error"
                : status === "DELIVERED"
                  ? "bg-secondary-container text-on-secondary-container border-secondary"
                  : "bg-tertiary-container text-on-tertiary-container border-border-ink",
            )}
          >
            {status.replaceAll("_", " ")}
          </span>
        </div>
      </div>

      {!cancelled && (
        <div className="grid grid-cols-5 gap-1.5">
          {ORDER_STEPS.map((step, idx) => {
            const done = currentIdx >= idx;
            return (
              <div key={step.key} className="space-y-1">
                <div
                  className={cn(
                    "h-1.5 rounded-full transition-colors",
                    done ? "bg-primary" : "bg-surface-container",
                  )}
                />
                <p
                  className={cn(
                    "text-[10px] leading-tight text-center font-medium",
                    done ? "text-on-surface" : "text-on-surface-variant",
                  )}
                >
                  {step.label}
                </p>
              </div>
            );
          })}
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-[12px]">
        <span className="font-mono text-on-surface-variant">
          {typeof totalInr === "number" ? `${formatRupees(totalInr)} · ` : ""}
          {cancelled
            ? "Order cancelled"
            : status === "DELIVERED"
              ? "Delivered"
              : typeof eta === "number"
                ? `ETA ~${eta} min`
                : "Updating status..."}
        </span>
        <Link
          href={`/orders/${encodeURIComponent(orderId)}`}
          className="inline-flex items-center gap-1 font-semibold text-primary hover:underline"
        >
          View order
          <ArrowRight className="w-3.5 h-3.5" />
        </Link>
      </div>
    </div>
  );
}
