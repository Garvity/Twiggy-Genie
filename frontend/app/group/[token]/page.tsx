"use client";

import { useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  Check,
  Clock,
  Copy,
  Loader2,
  MapPin,
  Minus,
  Plus,
  ShieldCheck,
  ShoppingBag,
  Trash2,
  Users,
  XCircle,
} from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { DishImage } from "@/components/ui/dish-image";
import { GuardrailAlert } from "@/components/ui/guardrail-alert";
import { RequireAuth } from "@/components/ui/require-auth";
import { DietDot, SpiceMeter } from "@/components/ui/safety-badges";
import { api } from "@/lib/api";
import { isApiError } from "@/lib/errors";
import { formatPaise } from "@/lib/money";
import type { GroupOrderContributionOut } from "@/lib/types";

function GroupOrderRoomContent() {
  const params = useParams<{ token: string }>();
  const shareToken = typeof params?.token === "string" ? params.token : "";
  const queryClient = useQueryClient();

  const [alert, setAlert] = useState<{ code?: string; message: string } | null>(null);
  const [copied, setCopied] = useState(false);

  const query = useQuery({
    queryKey: ["group-order", shareToken],
    queryFn: () => api.getGroupOrder(shareToken),
    enabled: Boolean(shareToken),
    retry: false,
    refetchInterval: 10000,
  });

  const joinMutation = useMutation({
    mutationFn: () => api.joinGroupOrder(shareToken),
    onSuccess: (updated) => {
      setAlert(null);
      queryClient.setQueryData(["group-order", shareToken], updated);
    },
    onError: (err: unknown) => {
      setAlert(
        isApiError(err)
          ? { code: err.code, message: err.message }
          : { message: "Could not join this group order." },
      );
    },
  });

  const upsertMutation = useMutation({
    mutationFn: (payload: {
      dishId: string;
      qty: number;
      mode: "add" | "set";
      memberUserId?: string;
    }) =>
      payload.mode === "set" && payload.qty <= 0
        ? api.removeGroupOrderItem(shareToken, payload.dishId, payload.memberUserId)
        : api.upsertGroupOrderItem(shareToken, {
            dish_id: payload.dishId,
            qty: payload.qty,
            mode: payload.mode,
            ...(payload.memberUserId ? { member_user_id: payload.memberUserId } : {}),
          }),
    onSuccess: (updated) => {
      setAlert(null);
      queryClient.setQueryData(["group-order", shareToken], updated);
      if (updated.is_owner) {
        void queryClient.invalidateQueries({ queryKey: ["cart"] });
        void queryClient.invalidateQueries({ queryKey: ["group-order-active"] });
      }
    },
    onError: (err: unknown) => {
      setAlert(
        isApiError(err)
          ? { code: err.code, message: err.message }
          : { message: "Could not update item in group order." },
      );
    },
  });

  const revokeMutation = useMutation({
    mutationFn: () => api.revokeGroupOrder(shareToken),
    onSuccess: () => {
      setAlert(null);
      void queryClient.invalidateQueries({ queryKey: ["group-order", shareToken] });
      void queryClient.invalidateQueries({ queryKey: ["group-order-active"] });
    },
    onError: (err: unknown) => {
      setAlert(
        isApiError(err)
          ? { code: err.code, message: err.message }
          : { message: "Could not revoke this group-order link." },
      );
    },
  });

  if (query.isLoading) {
    return (
      <div className="max-w-6xl mx-auto px-4 md:px-6 py-10">
        <div className="h-64 rounded-3xl bg-surface-lowest border border-outline-variant animate-pulse" />
      </div>
    );
  }

  if (query.isError || !query.data) {
    const err = query.error;
    const isGone = isApiError(err) && err.status === 410;
    return (
      <div className="max-w-xl mx-auto px-4 py-14">
        <div className="rounded-3xl bg-surface-lowest border-2 border-border-ink paper-card p-8 text-center space-y-4">
          <div className="w-12 h-12 mx-auto rounded-2xl bg-error-container text-error border border-error flex items-center justify-center">
            <XCircle className="w-6 h-6" />
          </div>
          <h1 className="font-headline font-bold text-[26px]">
            {isGone ? "Group order link closed" : "Group order not found"}
          </h1>
          <p className="text-[14px] text-on-surface-variant">
            {isApiError(err)
              ? err.message
              : "This link may be invalid, expired, or revoked by the host."}
          </p>
          <div className="flex justify-center gap-3 pt-2">
            <Link
              href="/browse"
              className="px-5 py-2.5 rounded-full bg-primary text-on-primary border-2 border-border-ink paper-card-sm text-[13px] font-semibold"
            >
              Browse restaurants
            </Link>
            <Link
              href="/cart"
              className="px-5 py-2.5 rounded-full bg-surface-lowest border border-border-ink text-[13px] font-semibold hover:bg-surface-low"
            >
              My personal cart
            </Link>
          </div>
        </div>
      </div>
    );
  }

  const order = query.data;
  const shareUrl =
    typeof window !== "undefined" ? `${window.location.origin}/group/${shareToken}` : "";

  const myQtyByDish = new Map<string, number>();
  const groupedByMember = new Map<
    string,
    { displayName: string; role: "owner" | "participant"; isYou: boolean; items: GroupOrderContributionOut[] }
  >();

  for (const item of order.contributions) {
    if (item.is_you) {
      myQtyByDish.set(item.dish_id, item.qty);
    }
    const existing = groupedByMember.get(item.user_id);
    if (existing) {
      existing.items.push(item);
    } else {
      groupedByMember.set(item.user_id, {
        displayName: item.display_name,
        role: item.role,
        isYou: item.is_you,
        items: [item],
      });
    }
  }

  const handleCopyLink = async () => {
    try {
      await navigator.clipboard.writeText(shareUrl);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setAlert({ message: "Could not copy link automatically." });
    }
  };

  return (
    <div className="max-w-6xl mx-auto px-4 md:px-6 py-6 space-y-6">
      {/* Group Order Banner */}
      <section className="rounded-3xl bg-surface-lowest border-2 border-secondary paper-card p-5 sm:p-6 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-secondary-container text-on-secondary-container border border-secondary text-[12px] font-bold">
                <Users className="w-3.5 h-3.5" />
                Group Order · Hosted by {order.owner_name}
              </span>
              <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-surface-low border border-outline-variant font-mono text-[11px] text-on-surface-variant">
                <Clock className="w-3 h-3" />
                Expires{" "}
                {new Date(order.expires_at).toLocaleTimeString([], {
                  hour: "2-digit",
                  minute: "2-digit",
                })}
              </span>
            </div>
            <h1 className="font-headline font-bold text-[28px] sm:text-[32px] leading-9">
              {order.restaurant_name}
            </h1>
            <p className="inline-flex items-center gap-1.5 text-[13px] text-on-surface-variant">
              <MapPin className="w-3.5 h-3.5 text-primary" />
              {order.restaurant_city} ·{" "}
              {order.is_owner
                ? "You are the host. Only you can place this order."
                : "Items you add go into the host's group cart — your personal cart stays untouched."}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {order.is_owner && (
              <>
                <button
                  type="button"
                  onClick={() => void handleCopyLink()}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full bg-surface-lowest border border-border-ink paper-card-sm text-[12px] font-semibold hover:bg-surface-low cursor-pointer"
                >
                  {copied ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                  {copied ? "Copied!" : "Copy link"}
                </button>
                <button
                  type="button"
                  disabled={revokeMutation.isPending}
                  onClick={() => revokeMutation.mutate()}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full bg-error-container text-on-error-container border border-error text-[12px] font-semibold cursor-pointer disabled:opacity-50"
                >
                  Revoke link
                </button>
              </>
            )}
            {!order.is_member && (
              <button
                type="button"
                disabled={joinMutation.isPending}
                onClick={() => joinMutation.mutate()}
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-full bg-primary text-on-primary border-2 border-border-ink paper-card-sm text-[14px] font-semibold cursor-pointer disabled:opacity-50"
              >
                {joinMutation.isPending ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <Users className="w-4 h-4" />
                )}
                Join group order
              </button>
            )}
          </div>
        </div>

        {/* Participant pills */}
        <div className="flex flex-wrap items-center gap-2 pt-1 border-t border-surface-container">
          {order.members.map((member) => (
            <span
              key={member.user_id}
              className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-surface-low border border-outline-variant text-[12px]"
            >
              <span className="font-semibold">
                {member.display_name}
                {member.is_you ? " (You)" : ""}
              </span>
              {member.role === "owner" && (
                <span className="text-[10px] font-bold uppercase text-primary">Host</span>
              )}
              <span className="font-mono text-[11px] text-on-surface-variant">
                {member.item_count} item{member.item_count === 1 ? "" : "s"}
              </span>
            </span>
          ))}
        </div>
      </section>

      {alert && (
        <GuardrailAlert
          code={alert.code}
          message={alert.message}
          onDismiss={() => setAlert(null)}
        />
      )}

      <div className="grid lg:grid-cols-12 gap-6 items-start">
        {/* Menu grid for the group order's single restaurant */}
        <div className="lg:col-span-7 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <h2 className="font-headline font-semibold text-[22px]">
              Menu · {order.restaurant_name}
            </h2>
            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-secondary-container text-on-secondary-container border border-secondary text-[11px] font-semibold">
              <ShieldCheck className="w-3 h-3" />
              Host-safe dishes
            </span>
          </div>

          {!order.is_member && (
            <div className="rounded-2xl bg-tertiary-container text-on-tertiary-container border border-border-ink p-3.5 text-[13px] font-medium">
              Click <strong>Join group order</strong> above to start adding your dishes.
            </div>
          )}

          <div className="grid sm:grid-cols-2 gap-3">
            {order.menu.map((dish) => {
              const myQty = myQtyByDish.get(dish.id) ?? 0;
              return (
                <div
                  key={dish.id}
                  className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card-sm overflow-hidden flex flex-col justify-between"
                >
                  <div className="relative aspect-[16/9] bg-surface-low border-b border-outline-variant">
                    <DishImage
                      src={dish.image_url}
                      alt={dish.name}
                      fallbackLabel={dish.name}
                      sizes="(max-width: 640px) 100vw, 320px"
                    />
                    <span className="absolute top-2 right-2 px-2 py-0.5 rounded-full bg-surface-lowest/95 border border-border-ink font-mono text-[12px] font-semibold tabular-nums">
                      {formatPaise(dish.price_paise)}
                    </span>
                  </div>
                  <div className="p-3 space-y-2.5 flex-1 flex flex-col justify-between">
                    <div className="space-y-1.5">
                      <div className="flex items-start gap-2 min-w-0">
                        <DietDot dietClass={dish.diet_class} size="sm" className="mt-0.5" />
                        <p className="text-[14px] font-semibold leading-4 truncate">{dish.name}</p>
                      </div>
                      <SpiceMeter level={dish.spice_level} />
                    </div>

                    <div className="flex items-center justify-between pt-2 border-t border-surface-container">
                      <span className="text-[11px] font-mono text-on-surface-variant">
                        {dish.prep_minutes}m prep
                      </span>

                      {myQty === 0 ? (
                        <button
                          type="button"
                          disabled={!order.is_member || upsertMutation.isPending}
                          onClick={() =>
                            upsertMutation.mutate({ dishId: dish.id, qty: 1, mode: "add" })
                          }
                          className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-primary text-on-primary border border-border-ink text-[12px] font-semibold cursor-pointer disabled:opacity-50"
                        >
                          <Plus className="w-3.5 h-3.5" />
                          Add
                        </button>
                      ) : (
                        <div className="inline-flex items-center gap-1 rounded-full bg-surface-low border border-border-ink p-0.5">
                          <button
                            type="button"
                            disabled={upsertMutation.isPending}
                            onClick={() =>
                              upsertMutation.mutate({
                                dishId: dish.id,
                                qty: myQty - 1,
                                mode: "set",
                              })
                            }
                            aria-label={`Decrease your ${dish.name}`}
                            className="w-6 h-6 rounded-full hover:bg-surface-container flex items-center justify-center cursor-pointer disabled:opacity-50"
                          >
                            <Minus className="w-3 h-3" />
                          </button>
                          <span className="min-w-[18px] text-center font-mono text-[12px] font-semibold tabular-nums">
                            {myQty}
                          </span>
                          <button
                            type="button"
                            disabled={upsertMutation.isPending}
                            onClick={() =>
                              upsertMutation.mutate({
                                dishId: dish.id,
                                qty: myQty + 1,
                                mode: "set",
                              })
                            }
                            aria-label={`Increase your ${dish.name}`}
                            className="w-6 h-6 rounded-full bg-primary text-on-primary flex items-center justify-center cursor-pointer disabled:opacity-50"
                          >
                            <Plus className="w-3 h-3" />
                          </button>
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Group cart contributions panel */}
        <aside className="lg:col-span-5 space-y-4 lg:sticky lg:top-24">
          <div className="rounded-2xl bg-surface-lowest border-2 border-border-ink paper-card p-5 space-y-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="font-headline font-semibold text-[22px]">Group cart</h2>
              <span className="px-2.5 py-0.5 rounded-full bg-surface-low border border-outline-variant font-mono text-[11px] font-medium">
                {order.item_count} item{order.item_count === 1 ? "" : "s"}
              </span>
            </div>

            {order.contributions.length === 0 ? (
              <div className="rounded-xl border border-dashed border-outline-variant p-6 text-center space-y-1.5">
                <ShoppingBag className="w-6 h-6 text-on-surface-variant mx-auto" />
                <p className="text-[13px] text-on-surface-variant">
                  No items added yet. Join and pick your dishes!
                </p>
              </div>
            ) : (
              <div className="space-y-3">
                {Array.from(groupedByMember.entries()).map(([uid, group]) => (
                  <div
                    key={uid}
                    className="rounded-xl bg-surface-low border border-outline-variant p-3 space-y-2"
                  >
                    <div className="flex items-center justify-between gap-2 pb-1.5 border-b border-surface-container">
                      <span className="text-[13px] font-bold">
                        {group.displayName}
                        {group.isYou ? " (You)" : ""}
                      </span>
                      <span className="text-[10px] font-bold uppercase text-on-surface-variant">
                        {group.role === "owner" ? "Host" : "Participant"}
                      </span>
                    </div>
                    {group.items.map((item) => (
                      <div
                        key={`${item.user_id}-${item.dish_id}`}
                        className="flex items-center justify-between gap-2 text-[13px]"
                      >
                        <div className="min-w-0">
                          <p className="font-medium truncate">{item.name}</p>
                          <p className="text-[11px] font-mono text-on-surface-variant">
                            {formatPaise(item.line_total_paise)}
                          </p>
                        </div>
                        {item.can_edit ? (
                          <div className="flex items-center gap-1.5 shrink-0">
                            <div className="inline-flex items-center gap-1 rounded-full bg-surface-lowest border border-border-ink p-0.5">
                              <button
                                type="button"
                                disabled={upsertMutation.isPending}
                                onClick={() =>
                                  upsertMutation.mutate({
                                    dishId: item.dish_id,
                                    qty: item.qty - 1,
                                    mode: "set",
                                    memberUserId: order.is_owner ? item.user_id : undefined,
                                  })
                                }
                                aria-label={`Decrease ${item.name}`}
                                className="w-6 h-6 rounded-full hover:bg-surface-low flex items-center justify-center cursor-pointer disabled:opacity-50"
                              >
                                <Minus className="w-3 h-3" />
                              </button>
                              <span className="min-w-[16px] text-center font-mono text-[11px] font-semibold tabular-nums">
                                {item.qty}
                              </span>
                              <button
                                type="button"
                                disabled={upsertMutation.isPending}
                                onClick={() =>
                                  upsertMutation.mutate({
                                    dishId: item.dish_id,
                                    qty: item.qty + 1,
                                    mode: "set",
                                    memberUserId: order.is_owner ? item.user_id : undefined,
                                  })
                                }
                                aria-label={`Increase ${item.name}`}
                                className="w-6 h-6 rounded-full bg-primary text-on-primary flex items-center justify-center cursor-pointer disabled:opacity-50"
                              >
                                <Plus className="w-3 h-3" />
                              </button>
                            </div>
                            <button
                              type="button"
                              disabled={upsertMutation.isPending}
                              onClick={() =>
                                upsertMutation.mutate({
                                  dishId: item.dish_id,
                                  qty: 0,
                                  mode: "set",
                                  memberUserId: order.is_owner ? item.user_id : undefined,
                                })
                              }
                              aria-label={`Remove ${item.name}`}
                              className="p-1 text-on-surface-variant hover:text-error cursor-pointer disabled:opacity-50"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        ) : (
                          <span className="font-mono text-[12px] font-semibold shrink-0">
                            ×{item.qty}
                          </span>
                        )}
                      </div>
                    ))}
                  </div>
                ))}
              </div>
            )}

            <div className="flex items-end justify-between pt-3 border-t border-outline-variant">
              <span className="font-semibold text-[14px]">Group total</span>
              <span className="font-headline font-bold text-[26px] leading-8 tabular-nums">
                {formatPaise(order.total_paise)}
              </span>
            </div>

            {order.can_checkout ? (
              <Link
                href="/cart"
                className="w-full inline-flex items-center justify-center gap-2 py-3 rounded-full bg-primary text-on-primary border-2 border-border-ink paper-card paper-card-press text-[14px] font-semibold"
              >
                Review &amp; place order
                <ArrowRight className="w-4 h-4" />
              </Link>
            ) : (
              <div className="rounded-xl bg-surface-low border border-outline-variant px-3 py-2.5 text-[12px] text-on-surface-variant text-center">
                Only <strong className="text-on-surface">{order.owner_name}</strong> can check
                out and place this group order.
              </div>
            )}
          </div>
        </aside>
      </div>
    </div>
  );
}

export default function GroupOrderPage() {
  return (
    <AppShell>
      <RequireAuth title="Sign in to join this group order">
        <GroupOrderRoomContent />
      </RequireAuth>
    </AppShell>
  );
}
