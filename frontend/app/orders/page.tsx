"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  Clock,
  ReceiptText,
  RotateCcw,
  ShieldCheck,
} from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { useAddToCart, useCart } from "@/components/hooks/use-cart";
import { useAuth } from "@/components/providers/auth-provider";
import { GuardrailAlert } from "@/components/ui/guardrail-alert";
import { ReplaceCartModal } from "@/components/ui/replace-cart-modal";
import { RequireAuth } from "@/components/ui/require-auth";
import { api } from "@/lib/api";
import { TERMINAL_STATUSES } from "@/lib/constants";
import { isApiError } from "@/lib/errors";
import { formatPaise } from "@/lib/money";
import type { OrderOut } from "@/lib/types";
import { cn } from "@/lib/utils";

type FilterTab = "all" | "active" | "delivered" | "cancelled";

function statusBadgeClasses(status: string): string {
  if (status === "DELIVERED") {
    return "bg-secondary-container text-on-secondary-container border-secondary";
  }
  if (status === "CANCELLED") {
    return "bg-error-container text-on-error-container border-error/60";
  }
  return "bg-tertiary-container text-on-tertiary-container border-border-ink";
}

function OrdersContent() {
  const router = useRouter();
  const { profile } = useAuth();
  const { data: cart } = useCart();
  const addToCart = useAddToCart();

  const [filter, setFilter] = useState<FilterTab>("all");
  const [alert, setAlert] = useState<{ code?: string; message: string } | null>(null);
  const [pendingReorder, setPendingReorder] = useState<OrderOut | null>(null);
  const [reorderingId, setReorderingId] = useState<string | null>(null);

  const { data: orders, isLoading, error } = useQuery({
    queryKey: ["orders", profile?.id],
    queryFn: () => api.listOrders(40),
    enabled: Boolean(profile),
  });

  const filtered = useMemo(() => {
    const list = orders ?? [];
    if (filter === "active") return list.filter((o) => !TERMINAL_STATUSES.has(o.status));
    if (filter === "delivered") return list.filter((o) => o.status === "DELIVERED");
    if (filter === "cancelled") return list.filter((o) => o.status === "CANCELLED");
    return list;
  }, [orders, filter]);

  const handleReorder = async (order: OrderOut, replaceCart = false) => {
    if (order.items.length === 0) return;
    setAlert(null);
    setReorderingId(order.id);
    try {
      for (let i = 0; i < order.items.length; i++) {
        const line = order.items[i];
        // Use idempotent mode="set" so retrying after a partial failure never doubles quantities.
        await addToCart.mutateAsync({
          dish_id: line.dish_id,
          qty: line.qty,
          mode: "set",
          replace_cart: replaceCart && i === 0,
        });
      }
      setPendingReorder(null);
      router.push("/cart");
    } catch (err) {
      if (isApiError(err) && err.code === "CART_RESTAURANT_MISMATCH") {
        setPendingReorder(order);
        return;
      }
      setAlert(
        isApiError(err)
          ? { code: err.code, message: err.message }
          : { message: "Could not reorder items." },
      );
    } finally {
      setReorderingId(null);
    }
  };

  return (
    <div className="max-w-5xl mx-auto px-4 md:px-6 py-7 space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-1">
          <h1 className="font-headline font-bold text-[32px] leading-9">Your Orders</h1>
          <p className="text-[14px] text-on-surface-variant">
            Live order tracking, safety-verified receipts, and one-tap reorders.
          </p>
        </div>

        <div
          role="tablist"
          aria-label="Filter orders"
          className="inline-flex p-1 rounded-full bg-surface-low border border-outline-variant"
        >
          {(["all", "active", "delivered", "cancelled"] as const).map((tab) => (
            <button
              key={tab}
              type="button"
              role="tab"
              aria-selected={filter === tab}
              onClick={() => setFilter(tab)}
              className={cn(
                "px-3.5 py-1 rounded-full text-[12px] font-semibold capitalize cursor-pointer transition-colors",
                filter === tab
                  ? "bg-surface-lowest text-on-surface border border-border-ink paper-card-sm"
                  : "text-on-surface-variant hover:text-on-surface",
              )}
            >
              {tab}
            </button>
          ))}
        </div>
      </div>

      {alert && (
        <GuardrailAlert
          code={alert.code}
          message={alert.message}
          onDismiss={() => setAlert(null)}
        />
      )}

      {error && (
        <GuardrailAlert
          code={isApiError(error) ? error.code : undefined}
          message={isApiError(error) ? error.message : "Failed to load orders."}
        />
      )}

      {isLoading ? (
        <div className="space-y-4">
          {Array.from({ length: 3 }).map((_, idx) => (
            <div
              key={idx}
              className="h-36 rounded-2xl bg-surface-lowest border border-outline-variant animate-pulse"
            />
          ))}
        </div>
      ) : filtered.length === 0 ? (
        <div className="rounded-3xl bg-surface-lowest border-[1.5px] border-border-ink paper-card p-12 text-center space-y-4">
          <ReceiptText className="w-8 h-8 mx-auto text-on-surface-variant" />
          <div className="space-y-1">
            <h2 className="font-headline text-[22px] font-semibold">No orders yet</h2>
            <p className="text-[14px] text-on-surface-variant">
              Place your first safe meal through Genie or Browse.
            </p>
          </div>
          <Link
            href="/genie"
            className="inline-flex px-6 py-2.5 rounded-full bg-primary text-on-primary border-2 border-border-ink paper-card text-[14px] font-semibold"
          >
            Start ordering with Genie
          </Link>
        </div>
      ) : (
        <div className="space-y-4">
          {filtered.map((order) => {
            const isTerminal = TERMINAL_STATUSES.has(order.status);
            return (
              <article
                key={order.id}
                className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card p-5 space-y-4"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="font-headline font-semibold text-[22px] leading-7">
                        {order.restaurant_name || order.restaurant_id}
                      </h2>
                      <span
                        className={cn(
                          "px-2.5 py-0.5 rounded-full border text-[11px] font-bold uppercase tracking-wide",
                          statusBadgeClasses(order.status),
                        )}
                      >
                        {order.status.replaceAll("_", " ")}
                      </span>
                    </div>
                    <p className="text-[12px] font-mono text-on-surface-variant">
                      Order {order.id.slice(0, 8)} ·{" "}
                      {new Date(order.placed_at).toLocaleString([], {
                        day: "numeric",
                        month: "short",
                        hour: "2-digit",
                        minute: "2-digit",
                      })}
                      {order.address_snapshot.city ? ` · ${order.address_snapshot.city}` : ""}
                    </p>
                  </div>

                  <p className="font-headline font-bold text-[24px] leading-8 tabular-nums">
                    {formatPaise(order.total_paise)}
                  </p>
                </div>

                <div className="border-y border-surface-container py-2.5 space-y-1 text-[13px]">
                  {order.items.map((item) => (
                    <div key={item.dish_id} className="flex justify-between gap-2">
                      <span>
                        {item.qty} × {item.name}
                      </span>
                      <span className="font-mono tabular-nums text-on-surface-variant">
                        {formatPaise(item.line_total_paise)}
                      </span>
                    </div>
                  ))}
                </div>

                <div className="flex flex-wrap items-center justify-between gap-3">
                  <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-secondary-container text-on-secondary-container border border-secondary text-[11px] font-bold">
                    {isTerminal ? (
                      <ShieldCheck className="w-3.5 h-3.5" />
                    ) : (
                      <Clock className="w-3.5 h-3.5" />
                    )}
                    {isTerminal
                      ? "Guardrail-verified order"
                      : `ETA ${order.eta_minutes} min · live updates`}
                  </span>

                  <div className="flex items-center gap-2">
                    <Link
                      href={`/orders/${order.id}`}
                      className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-full bg-surface-lowest border border-border-ink paper-card-sm text-[13px] font-semibold hover:bg-surface-low"
                    >
                      {isTerminal ? "Details" : "Track live"}
                      <ArrowRight className="w-3.5 h-3.5" />
                    </Link>

                    <button
                      type="button"
                      disabled={reorderingId === order.id}
                      onClick={() => handleReorder(order)}
                      className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-full bg-primary text-on-primary border border-border-ink paper-card-sm text-[13px] font-semibold hover:opacity-95 cursor-pointer disabled:opacity-50"
                    >
                      <RotateCcw className="w-3.5 h-3.5" />
                      {reorderingId === order.id ? "Adding..." : "Order again"}
                    </button>
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}

      <ReplaceCartModal
        open={Boolean(pendingReorder)}
        currentRestaurant={cart?.restaurant_name}
        newRestaurant={pendingReorder?.restaurant_name}
        dishName={`${pendingReorder?.items.length ?? 0} item(s) from this order`}
        isSubmitting={addToCart.isPending}
        onCancel={() => setPendingReorder(null)}
        onConfirm={() => {
          if (pendingReorder) void handleReorder(pendingReorder, true);
        }}
      />
    </div>
  );
}

export default function OrdersPage() {
  return (
    <AppShell>
      <RequireAuth title="Sign in to view your orders">
        <OrdersContent />
      </RequireAuth>
    </AppShell>
  );
}
