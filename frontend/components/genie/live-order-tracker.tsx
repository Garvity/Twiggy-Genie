"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, Bike, CheckCircle2, Radio, XCircle } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { formatRupees } from "@/lib/money";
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

const TERMINAL_STATUSES = new Set(["DELIVERED", "CANCELLED"]);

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

  const isTerminal = TERMINAL_STATUSES.has(status);

  useEffect(() => {
    if (!token || !orderId || TERMINAL_STATUSES.has(initialStatus)) return;
    const controller = new AbortController();

    async function subscribe() {
      setLive(true);
      try {
        await streamSse(
          `/api/orders/${encodeURIComponent(orderId)}/events?poll_seconds=2&max_ticks=60`,
          {
            method: "GET",
            token,
            signal: controller.signal,
            onEvent: (ev) => {
              if (ev.event !== "status") return;
              try {
                const parsed = JSON.parse(ev.data) as OrderOut;
                setStatus(parsed.status);
                setEta(parsed.eta_minutes);
                onStatusChange?.(parsed.status, parsed.eta_minutes);
                void queryClient.invalidateQueries({ queryKey: ["orders"] });
                if (TERMINAL_STATUSES.has(parsed.status)) {
                  setLive(false);
                }
              } catch {
                // Ignore malformed SSE payload.
              }
            },
          },
        );
      } catch {
        // Silently degrade to last known status on network abort/error.
      } finally {
        setLive(false);
      }
    }

    void subscribe();
    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orderId, token, initialStatus]);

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
