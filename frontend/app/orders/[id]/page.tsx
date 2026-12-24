"use client";

import { Suspense, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  CheckCircle2,
  Clock,
  Loader2,
  MapPin,
  Radio,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { useAuth } from "@/components/providers/auth-provider";
import { GuardrailAlert } from "@/components/ui/guardrail-alert";
import { RequireAuth } from "@/components/ui/require-auth";
import { api } from "@/lib/api";
import {
  CANCELLABLE_STATUSES,
  ORDER_STATUS_STEPS,
  TERMINAL_STATUSES,
} from "@/lib/constants";
import { isApiError } from "@/lib/errors";
import { formatPaise } from "@/lib/money";
import { streamSse } from "@/lib/sse";
import type { OrderOut } from "@/lib/types";
import { cn } from "@/lib/utils";

function OrderTrackingContent() {
  const params = useParams<{ id: string }>();
  const orderId = params?.id ?? "";
  const { token } = useAuth();
  const queryClient = useQueryClient();

  const [order, setOrder] = useState<OrderOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [streamActive, setStreamActive] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [error, setError] = useState<{ code?: string; message: string } | null>(null);
  const currentOrderIdRef = useRef(orderId);

  useEffect(() => {
    currentOrderIdRef.current = orderId;
  }, [orderId]);

  useEffect(() => {
    if (!orderId || !token) return;
    const controller = new AbortController();
    let active = true;
    let latestStatus: string | null = null;

    const start = async () => {
      // Clear any previously displayed order immediately when switching order IDs.
      setOrder(null);
      setLoading(true);
      setStreamActive(false);
      setError(null);

      try {
        const initial = await api.getOrder(orderId, controller.signal);
        if (!active) return;
        latestStatus = initial.status;
        setOrder(initial);
        setLoading(false);

        if (TERMINAL_STATUSES.has(initial.status)) return;

        setStreamActive(true);
        const maxReconnects = 5;
        for (let attempt = 0; attempt <= maxReconnects; attempt++) {
          if (!active || controller.signal.aborted) break;
          await streamSse(
            `/api/orders/${encodeURIComponent(orderId)}/events?poll_seconds=1.5&max_ticks=60`,
            {
              method: "GET",
              token,
              signal: controller.signal,
              onEvent: (ev) => {
                if (!active || ev.event !== "status") return;
                try {
                  const updated = JSON.parse(ev.data) as OrderOut;
                  latestStatus = updated.status;
                  setOrder(updated);
                  void queryClient.invalidateQueries({ queryKey: ["orders"] });
                  if (TERMINAL_STATUSES.has(updated.status)) {
                    setStreamActive(false);
                  }
                } catch {
                  // ignore malformed frame
                }
              },
            },
          );
          if (!active || controller.signal.aborted) break;
          if (latestStatus && TERMINAL_STATUSES.has(latestStatus)) break;
          if (attempt < maxReconnects) {
            await new Promise((resolve) => window.setTimeout(resolve, 2000));
          }
        }
      } catch (err) {
        if (active && !controller.signal.aborted) {
          setError(
            isApiError(err)
              ? { code: err.code, message: err.message }
              : { message: "Could not load order tracking." },
          );
        }
      } finally {
        if (active) {
          setLoading(false);
          setStreamActive(false);
        }
      }
    };

    void start();
    return () => {
      active = false;
      controller.abort();
    };
  }, [orderId, token, queryClient]);

  const handleCancel = async () => {
    if (!order) return;
    const targetId = order.id;
    setError(null);
    setCancelling(true);
    try {
      const res = await api.cancelOrder(targetId);
      if (currentOrderIdRef.current !== targetId) return;
      setOrder((prev) =>
        prev && prev.id === targetId
          ? {
              ...prev,
              status: res.status,
              cancelled_at: res.cancelled_at,
              events: [...prev.events, { status: res.status, at: res.cancelled_at }],
            }
          : prev,
      );
      setStreamActive(false);
      void queryClient.invalidateQueries({ queryKey: ["orders"] });
    } catch (err) {
      if (currentOrderIdRef.current !== targetId) return;
      setError(
        isApiError(err)
          ? { code: err.code, message: err.message }
          : { message: "Could not cancel order." },
      );
    } finally {
      if (currentOrderIdRef.current === targetId) {
        setCancelling(false);
      }
    }
  };

  if (loading) {
    return (
      <div className="max-w-4xl mx-auto px-4 md:px-6 py-12 flex flex-col items-center gap-3 text-on-surface-variant">
        <Loader2 className="w-6 h-6 animate-spin text-primary" />
        <p className="text-[14px]">Opening live order stream...</p>
      </div>
    );
  }

  if (!order) {
    return (
      <div className="max-w-3xl mx-auto px-4 md:px-6 py-10 space-y-4">
        <Link
          href="/orders"
          className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-on-surface-variant hover:text-on-surface"
        >
          <ArrowLeft className="w-4 h-4" />
          Back to Orders
        </Link>
        <GuardrailAlert
          code={error?.code ?? "NOT_FOUND"}
          message={error?.message ?? "Order not found."}
        />
      </div>
    );
  }

  const currentIdx = ORDER_STATUS_STEPS.findIndex((s) => s.status === order.status);
  const isCancelled = order.status === "CANCELLED";
  const canCancel = CANCELLABLE_STATUSES.has(order.status);
  const eventTimeByStatus = new Map(order.events.map((e) => [e.status, e.at]));

  return (
    <div className="max-w-4xl mx-auto px-4 md:px-6 py-7 space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link
          href="/orders"
          className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-on-surface-variant hover:text-on-surface"
        >
          <ArrowLeft className="w-4 h-4" />
          Back to Orders
        </Link>

        <span
          className={cn(
            "inline-flex items-center gap-1.5 px-3 py-1 rounded-full border text-[11px] font-mono font-semibold",
            streamActive
              ? "bg-secondary-container text-on-secondary-container border-secondary"
              : "bg-surface-low text-on-surface-variant border-outline-variant",
          )}
        >
          <Radio className={cn("w-3.5 h-3.5", streamActive && "animate-pulse")} />
          {streamActive ? "SSE live" : isCancelled ? "Cancelled" : "Stream complete"}
        </span>
      </div>

      {error && (
        <GuardrailAlert
          code={error.code}
          message={error.message}
          onDismiss={() => setError(null)}
        />
      )}

      {/* Main status card */}
      <section className="rounded-3xl bg-surface-lowest border-2 border-border-ink paper-card p-6 space-y-6">
        <div className="flex flex-wrap items-start justify-between gap-4 pb-4 border-b border-outline-variant">
          <div className="space-y-1">
            <p className="text-[11px] font-bold uppercase tracking-wider text-on-surface-variant">
              Live order tracker
            </p>
            <h1 className="font-headline font-bold text-[30px] leading-9">
              {order.restaurant_name || order.restaurant_id}
            </h1>
            <p className="font-mono text-[12px] text-on-surface-variant">
              Order {order.id}
            </p>
          </div>

          <div className="text-left sm:text-right space-y-1">
            <span
              className={cn(
                "inline-flex items-center gap-1.5 px-3 py-1 rounded-full border text-[12px] font-bold uppercase",
                isCancelled
                  ? "bg-error-container text-on-error-container border-error"
                  : order.status === "DELIVERED"
                    ? "bg-secondary-container text-on-secondary-container border-secondary"
                    : "bg-tertiary-container text-on-tertiary-container border-border-ink",
              )}
            >
              {isCancelled ? (
                <XCircle className="w-3.5 h-3.5" />
              ) : order.status === "DELIVERED" ? (
                <CheckCircle2 className="w-3.5 h-3.5" />
              ) : (
                <Clock className="w-3.5 h-3.5" />
              )}
              {order.status.replaceAll("_", " ")}
            </span>
            {!isCancelled && order.status !== "DELIVERED" && (
              <p className="font-mono text-[12px] text-on-surface-variant">
                Estimated arrival: {order.eta_minutes} min
              </p>
            )}
          </div>
        </div>

        {/* Status timeline */}
        <div className="space-y-3">
          {ORDER_STATUS_STEPS.map((step, idx) => {
            const reached = !isCancelled && idx <= currentIdx;
            const current = !isCancelled && idx === currentIdx;
            const at = eventTimeByStatus.get(step.status);

            return (
              <div key={step.status} className="flex items-start gap-3.5">
                <div className="flex flex-col items-center">
                  <span
                    className={cn(
                      "w-7 h-7 rounded-full border-[1.5px] flex items-center justify-center shrink-0 transition-colors",
                      reached
                        ? "bg-secondary text-on-secondary border-border-ink"
                        : "bg-surface-low text-on-surface-variant border-outline-variant",
                      current && "ring-4 ring-secondary/20",
                    )}
                  >
                    {reached ? (
                      <CheckCircle2 className="w-4 h-4" />
                    ) : (
                      <span className="w-2 h-2 rounded-full bg-current" />
                    )}
                  </span>
                  {idx < ORDER_STATUS_STEPS.length - 1 && (
                    <span
                      className={cn(
                        "w-0.5 h-6",
                        !isCancelled && idx < currentIdx
                          ? "bg-secondary"
                          : "bg-outline-variant",
                      )}
                    />
                  )}
                </div>

                <div className="flex-1 pt-0.5 flex items-start justify-between gap-3">
                  <div>
                    <p
                      className={cn(
                        "text-[14px] font-semibold",
                        reached ? "text-on-surface" : "text-on-surface-variant",
                      )}
                    >
                      {step.label}
                    </p>
                    <p className="text-[12px] text-on-surface-variant">{step.hint}</p>
                  </div>
                  {at && (
                    <span className="font-mono text-[11px] text-on-surface-variant shrink-0">
                      {new Date(at).toLocaleTimeString([], {
                        hour: "2-digit",
                        minute: "2-digit",
                        second: "2-digit",
                      })}
                    </span>
                  )}
                </div>
              </div>
            );
          })}

          {isCancelled && (
            <GuardrailAlert
              tone="error"
              code="CANCELLED"
              title="Order cancelled"
              message={
                order.cancelled_at
                  ? `Cancelled at ${new Date(order.cancelled_at).toLocaleTimeString()}.`
                  : "This order was cancelled."
              }
            />
          )}
        </div>

        {canCancel && (
          <div className="pt-2 border-t border-outline-variant flex items-center justify-between gap-3 flex-wrap">
            <p className="text-[12px] text-on-surface-variant">
              Orders can be cancelled before they go <span className="font-mono">OUT_FOR_DELIVERY</span>.
            </p>
            <button
              type="button"
              onClick={handleCancel}
              disabled={cancelling}
              className="px-4 py-2 rounded-full bg-error-container text-on-error-container border border-error text-[13px] font-semibold hover:opacity-90 cursor-pointer disabled:opacity-50"
            >
              {cancelling ? "Cancelling..." : "Cancel order"}
            </button>
          </div>
        )}
      </section>

      {/* Receipt snapshot */}
      <section className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-headline font-semibold text-[20px]">Order receipt</h2>
          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-secondary-container text-on-secondary-container border border-secondary text-[11px] font-bold">
            <ShieldCheck className="w-3.5 h-3.5" />
            Ticket {order.confirmation_id.slice(0, 12)}
          </span>
        </div>

        <div className="space-y-2 text-[14px] border-y border-surface-container py-3">
          {order.items.map((item) => (
            <div key={item.dish_id} className="flex justify-between gap-3">
              <span>
                {item.qty} × {item.name}
              </span>
              <span className="font-mono tabular-nums">
                {formatPaise(item.line_total_paise)}
              </span>
            </div>
          ))}
        </div>

        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="flex items-start gap-2 text-[13px] text-on-surface-variant">
            <MapPin className="w-4 h-4 text-primary shrink-0 mt-0.5" />
            <span>
              {order.address_snapshot.address ||
                order.address_snapshot.city ||
                "Delivery address snapshot"}
            </span>
          </div>
          <div className="text-right">
            <p className="text-[12px] text-on-surface-variant">Total paid (COD)</p>
            <p className="font-headline font-bold text-[26px] leading-8 tabular-nums">
              {formatPaise(order.total_paise)}
            </p>
          </div>
        </div>
      </section>
    </div>
  );
}

export default function OrderTrackingPage() {
  return (
    <AppShell>
      <RequireAuth title="Sign in to track your order">
        <Suspense
          fallback={
            <div className="max-w-4xl mx-auto px-4 py-12 text-center text-on-surface-variant">
              Loading order...
            </div>
          }
        >
          <OrderTrackingContent />
        </Suspense>
      </RequireAuth>
    </AppShell>
  );
}
