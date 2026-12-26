"use client";

import { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Check,
  Clock,
  Copy,
  ExternalLink,
  Link2,
  Loader2,
  Minus,
  Plus,
  Trash2,
  Users,
  XCircle,
} from "lucide-react";
import { GuardrailAlert } from "@/components/ui/guardrail-alert";
import { api } from "@/lib/api";
import { isApiError } from "@/lib/errors";
import { formatPaise } from "@/lib/money";
import type { GroupOrderOut } from "@/lib/types";

interface GroupOrderPanelProps {
  hasCartItems: boolean;
}

export function GroupOrderPanel({ hasCartItems }: GroupOrderPanelProps) {
  const queryClient = useQueryClient();
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<{ code?: string; message: string } | null>(null);

  const activeQuery = useQuery({
    queryKey: ["group-order-active"],
    queryFn: () => api.getActiveGroupOrder(),
    enabled: hasCartItems,
    refetchInterval: (query) => (query.state.data ? 15000 : false),
  });

  const groupOrder: GroupOrderOut | null = activeQuery.data ?? null;

  const invalidateBoth = () => {
    void queryClient.invalidateQueries({ queryKey: ["group-order-active"] });
    void queryClient.invalidateQueries({ queryKey: ["cart"] });
  };

  const startMutation = useMutation({
    mutationFn: () => api.startGroupOrder(),
    onSuccess: (created) => {
      setError(null);
      queryClient.setQueryData(["group-order-active"], created);
      invalidateBoth();
    },
    onError: (err: unknown) => {
      setError(
        isApiError(err)
          ? { code: err.code, message: err.message }
          : { message: "Could not start a group order right now." },
      );
    },
  });

  const revokeMutation = useMutation({
    mutationFn: (token: string) => api.revokeGroupOrder(token),
    onSuccess: () => {
      setError(null);
      queryClient.setQueryData(["group-order-active"], null);
      invalidateBoth();
    },
    onError: (err: unknown) => {
      setError(
        isApiError(err)
          ? { code: err.code, message: err.message }
          : { message: "Could not revoke this group-order link." },
      );
    },
  });

  const updateItemMutation = useMutation({
    mutationFn: (args: {
      token: string;
      dishId: string;
      qty: number;
      memberUserId: string;
    }) =>
      args.qty <= 0
        ? api.removeGroupOrderItem(args.token, args.dishId, args.memberUserId)
        : api.upsertGroupOrderItem(args.token, {
            dish_id: args.dishId,
            qty: args.qty,
            mode: "set",
            member_user_id: args.memberUserId,
          }),
    onSuccess: (updated) => {
      setError(null);
      queryClient.setQueryData(
        ["group-order-active"],
        updated.status === "OPEN" ? updated : null,
      );
      invalidateBoth();
    },
    onError: (err: unknown) => {
      setError(
        isApiError(err)
          ? { code: err.code, message: err.message }
          : { message: "Could not update participant item." },
      );
    },
  });

  if (!hasCartItems) return null;

  const shareUrl =
    groupOrder?.share_path && typeof window !== "undefined"
      ? `${window.location.origin}${groupOrder.share_path}`
      : groupOrder?.share_path ?? "";

  const handleCopy = async () => {
    if (!shareUrl) return;
    try {
      await navigator.clipboard.writeText(shareUrl);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setError({ message: "Could not copy automatically. Please copy the link manually." });
    }
  };

  if (!groupOrder) {
    return (
      <section className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card-sm p-4 sm:p-5 space-y-3">
        {error && (
          <GuardrailAlert
            code={error.code}
            message={error.message}
            onDismiss={() => setError(null)}
          />
        )}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-start gap-3 min-w-0">
            <span className="w-9 h-9 rounded-xl bg-tertiary-container text-on-tertiary-container border border-border-ink flex items-center justify-center shrink-0">
              <Users className="w-4 h-4" />
            </span>
            <div className="min-w-0">
              <h2 className="font-headline font-semibold text-[18px] leading-6">
                Ordering with friends?
              </h2>
              <p className="text-[13px] text-on-surface-variant">
                Create a shareable link so friends can add items to this cart. Only you can check out.
              </p>
            </div>
          </div>
          <button
            type="button"
            disabled={startMutation.isPending || activeQuery.isLoading}
            onClick={() => startMutation.mutate()}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-secondary text-on-secondary border border-border-ink paper-card-sm text-[13px] font-semibold hover:opacity-95 cursor-pointer disabled:opacity-50 shrink-0"
          >
            {startMutation.isPending ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Link2 className="w-3.5 h-3.5" />
            )}
            Start group order
          </button>
        </div>
      </section>
    );
  }

  return (
    <section className="rounded-2xl bg-surface-lowest border-2 border-secondary paper-card p-4 sm:p-5 space-y-4">
      {error && (
        <GuardrailAlert
          code={error.code}
          message={error.message}
          onDismiss={() => setError(null)}
        />
      )}

      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-secondary-container text-on-secondary-container border border-secondary text-[11px] font-bold">
              <Users className="w-3 h-3" />
              Group Order Active
            </span>
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-surface-low border border-outline-variant font-mono text-[11px] text-on-surface-variant">
              <Clock className="w-3 h-3" />
              Expires{" "}
              {new Date(groupOrder.expires_at).toLocaleTimeString([], {
                hour: "2-digit",
                minute: "2-digit",
              })}
            </span>
          </div>
          <p className="text-[13px] text-on-surface-variant">
            Share this link with friends to add items from{" "}
            <strong className="text-on-surface">{groupOrder.restaurant_name}</strong>.
            Only you can place the final order.
          </p>
        </div>

        <button
          type="button"
          disabled={revokeMutation.isPending}
          onClick={() => {
            if (groupOrder.share_token) revokeMutation.mutate(groupOrder.share_token);
          }}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-error-container text-on-error-container border border-error text-[12px] font-semibold hover:opacity-90 cursor-pointer disabled:opacity-50 shrink-0"
        >
          {revokeMutation.isPending ? (
            <Loader2 className="w-3.5 h-3.5 animate-spin" />
          ) : (
            <XCircle className="w-3.5 h-3.5" />
          )}
          Revoke link
        </button>
      </div>

      {/* Shareable link bar */}
      <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
        <input
          type="text"
          readOnly
          value={shareUrl}
          aria-label="Shareable group order link"
          className="flex-1 min-w-0 px-3 py-2 rounded-xl bg-surface-low border border-border-ink font-mono text-[12px] focus:outline-none"
        />
        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={() => void handleCopy()}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full bg-primary text-on-primary border border-border-ink text-[12px] font-semibold cursor-pointer hover:opacity-95"
          >
            {copied ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
            {copied ? "Copied!" : "Copy link"}
          </button>
          {groupOrder.share_path && (
            <Link
              href={groupOrder.share_path}
              className="inline-flex items-center gap-1 px-3 py-2 rounded-full bg-surface-lowest border border-border-ink text-[12px] font-semibold hover:bg-surface-low"
            >
              Open
              <ExternalLink className="w-3.5 h-3.5" />
            </Link>
          )}
        </div>
      </div>

      {/* Participants summary chips */}
      <div className="flex flex-wrap items-center gap-2">
        {groupOrder.members.map((member) => (
          <span
            key={member.user_id}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-surface-low border border-outline-variant text-[12px] font-medium"
          >
            <span className="font-semibold">{member.display_name}</span>
            {member.role === "owner" && (
              <span className="text-[10px] font-bold uppercase text-primary">Host</span>
            )}
            <span className="font-mono text-[11px] text-on-surface-variant">
              {member.item_count} · {formatPaise(member.subtotal_paise)}
            </span>
          </span>
        ))}
      </div>

      {/* Contributions breakdown (host can edit/remove any member's item) */}
      {groupOrder.contributions.length > 0 && (
        <div className="space-y-2 border-t border-outline-variant pt-3">
          <p className="text-[11px] font-bold uppercase tracking-wider text-on-surface-variant">
            Contributions by participant
          </p>
          <div className="divide-y divide-surface-container rounded-xl border border-outline-variant bg-surface-low/60 overflow-hidden">
            {groupOrder.contributions.map((item) => (
              <div
                key={`${item.user_id}-${item.dish_id}`}
                className="px-3 py-2.5 flex flex-wrap items-center justify-between gap-2 text-[13px]"
              >
                <div className="min-w-0">
                  <p className="font-semibold truncate">{item.name}</p>
                  <p className="text-[11px] text-on-surface-variant">
                    Added by <strong className="text-on-surface">{item.display_name}</strong>
                    {item.is_you ? " (You)" : ""} · {formatPaise(item.unit_price_paise)} each
                  </p>
                </div>

                {groupOrder.share_token && item.can_edit && (
                  <div className="flex items-center gap-2 shrink-0">
                    <div className="inline-flex items-center gap-1 rounded-full bg-surface-lowest border border-border-ink p-0.5">
                      <button
                        type="button"
                        disabled={updateItemMutation.isPending}
                        onClick={() =>
                          updateItemMutation.mutate({
                            token: groupOrder.share_token!,
                            dishId: item.dish_id,
                            qty: item.qty - 1,
                            memberUserId: item.user_id,
                          })
                        }
                        aria-label={`Decrease ${item.name} for ${item.display_name}`}
                        className="w-6 h-6 rounded-full hover:bg-surface-low flex items-center justify-center cursor-pointer disabled:opacity-50"
                      >
                        <Minus className="w-3 h-3" />
                      </button>
                      <span className="min-w-[18px] text-center font-mono text-[12px] font-semibold tabular-nums">
                        {item.qty}
                      </span>
                      <button
                        type="button"
                        disabled={updateItemMutation.isPending}
                        onClick={() =>
                          updateItemMutation.mutate({
                            token: groupOrder.share_token!,
                            dishId: item.dish_id,
                            qty: item.qty + 1,
                            memberUserId: item.user_id,
                          })
                        }
                        aria-label={`Increase ${item.name} for ${item.display_name}`}
                        className="w-6 h-6 rounded-full bg-primary text-on-primary flex items-center justify-center cursor-pointer disabled:opacity-50"
                      >
                        <Plus className="w-3 h-3" />
                      </button>
                    </div>
                    <button
                      type="button"
                      disabled={updateItemMutation.isPending}
                      onClick={() =>
                        updateItemMutation.mutate({
                          token: groupOrder.share_token!,
                          dishId: item.dish_id,
                          qty: 0,
                          memberUserId: item.user_id,
                        })
                      }
                      aria-label={`Remove ${item.name} for ${item.display_name}`}
                      className="p-1 text-on-surface-variant hover:text-error cursor-pointer disabled:opacity-50"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
