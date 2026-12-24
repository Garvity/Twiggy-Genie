"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Banknote,
  CheckCircle2,
  Loader2,
  RefreshCw,
  X,
} from "lucide-react";
import { useAuth } from "@/components/providers/auth-provider";
import { GuardrailAlert } from "@/components/ui/guardrail-alert";
import { api } from "@/lib/api";
import { DIET_LABEL, formatAllergenName } from "@/lib/constants";
import { isApiError } from "@/lib/errors";
import { formatPaise } from "@/lib/money";
import { cn } from "@/lib/utils";

interface OrderPreviewModalProps {
  open: boolean;
  onClose: () => void;
}

const TOTAL_RING_CIRCUMFERENCE = 2 * Math.PI * 15; // r = 15

function OrderPreviewDialogBody({ onClose }: { onClose: () => void }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { profile } = useAuth();

  const [placing, setPlacing] = useState(false);
  const [ackHighValue, setAckHighValue] = useState(false);
  const [placeError, setPlaceError] = useState<{ code?: string; message: string } | null>(
    null,
  );
  const [nowMs, setNowMs] = useState(() => Date.now());

  const previewQuery = useQuery({
    queryKey: ["order-preview"],
    queryFn: () => api.previewOrder(),
    staleTime: 0,
    gcTime: 0,
    retry: false,
  });

  const preview = previewQuery.data ?? null;

  useEffect(() => {
    if (!preview?.expires_at) return;
    const id = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [preview?.expires_at]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !placing) {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [placing, onClose]);

  const secondsLeft = useMemo(() => {
    if (!preview?.expires_at) return 300;
    const expiresMs = new Date(preview.expires_at).getTime();
    return Math.max(0, Math.round((expiresMs - nowMs) / 1000));
  }, [preview, nowMs]);

  const formattedCountdown = useMemo(() => {
    const mins = Math.floor(secondsLeft / 60);
    const secs = secondsLeft % 60;
    return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  }, [secondsLeft]);

  const ringOffset = useMemo(() => {
    const ratio = Math.min(1, Math.max(0, secondsLeft / 300));
    return TOTAL_RING_CIRCUMFERENCE * (1 - ratio);
  }, [secondsLeft]);

  const handleRefresh = () => {
    setPlaceError(null);
    setAckHighValue(false);
    void previewQuery.refetch();
  };

  const handlePlaceOrder = async () => {
    if (!preview) return;
    setPlaceError(null);
    setPlacing(true);
    try {
      const order = await api.placeOrder({
        confirmation_id: preview.confirmation_id,
        ack_high_value: preview.requires_ack ? ackHighValue : false,
      });
      await queryClient.invalidateQueries({ queryKey: ["cart"] });
      await queryClient.invalidateQueries({ queryKey: ["orders"] });
      onClose();
      router.push(`/orders/${order.id}`);
    } catch (err) {
      setPlaceError(
        isApiError(err)
          ? { code: err.code, message: err.message }
          : { message: "Could not place order." },
      );
    } finally {
      setPlacing(false);
    }
  };

  const loading = previewQuery.isPending || previewQuery.isFetching;
  const queryError = previewQuery.error
    ? isApiError(previewQuery.error)
      ? { code: previewQuery.error.code, message: previewQuery.error.message }
      : { message: "Could not create order preview." }
    : null;
  const activeError = placeError ?? queryError;
  const isExpired = Boolean(preview && secondsLeft === 0);
  const canPlace =
    Boolean(preview) &&
    !loading &&
    !isExpired &&
    !placing &&
    (!preview?.requires_ack || ackHighValue);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55 backdrop-blur-[2px] overflow-y-auto"
      role="dialog"
      aria-modal="true"
      aria-labelledby="preview-modal-title"
      onClick={(e) => {
        if (e.target === e.currentTarget && !placing) onClose();
      }}
    >
      <section className="w-full max-w-xl rounded-3xl bg-surface-lowest border-2 border-border-ink paper-card p-6 space-y-5 my-auto">
        <div className="flex items-center justify-between gap-3 pb-3 border-b border-outline-variant">
          <h2
            id="preview-modal-title"
            className="font-headline font-bold text-[26px] leading-8"
          >
            Confirm your order
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close preview"
            className="w-8 h-8 rounded-full border border-transparent hover:border-border-ink hover:bg-surface-low flex items-center justify-center cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {loading && (
          <div className="py-12 flex flex-col items-center justify-center gap-3 text-on-surface-variant">
            <Loader2 className="w-6 h-6 animate-spin text-primary" />
            <p className="text-[14px] font-medium">
              Re-checking diet, allergens, and issuing confirmation ticket...
            </p>
          </div>
        )}

        {!loading && activeError && (
          <div className="space-y-4">
            <GuardrailAlert
              code={activeError.code}
              message={activeError.message}
              action={
                (activeError.code === "CONFIRMATION_EXPIRED" ||
                  activeError.code === "CONFIRMATION_CART_CHANGED" ||
                  activeError.code === "CONFIRMATION_USED") && (
                  <button
                    type="button"
                    onClick={handleRefresh}
                    className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-surface-lowest border border-border-ink text-[12px] font-semibold cursor-pointer"
                  >
                    <RefreshCw className="w-3.5 h-3.5" />
                    Refresh preview
                  </button>
                )
              }
            />
            {!preview && (
              <div className="flex justify-end">
                <button
                  type="button"
                  onClick={onClose}
                  className="px-5 py-2.5 rounded-full bg-surface-lowest border border-border-ink paper-card-sm text-[14px] font-semibold cursor-pointer"
                >
                  Back to cart
                </button>
              </div>
            )}
          </div>
        )}

        {!loading && preview && (
          <>
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-surface-low border border-outline-variant p-3.5">
              <div className="space-y-1 min-w-0">
                <span className="text-[11px] font-bold uppercase tracking-wider text-on-surface-variant block">
                  Confirmation ID
                </span>
                <span className="inline-block font-mono text-[12px] font-medium px-2 py-0.5 rounded bg-surface-lowest border border-border-ink truncate max-w-[260px]">
                  {preview.confirmation_id}
                </span>
              </div>

              <div className="flex items-center gap-2.5 shrink-0">
                <svg viewBox="0 0 36 36" className="w-10 h-10 -rotate-90" aria-hidden="true">
                  <circle
                    cx="18"
                    cy="18"
                    r="15"
                    fill="none"
                    className="stroke-surface-high"
                    strokeWidth="3"
                  />
                  <circle
                    cx="18"
                    cy="18"
                    r="15"
                    fill="none"
                    className={isExpired ? "stroke-error" : "stroke-terracotta"}
                    strokeWidth="3"
                    strokeDasharray={TOTAL_RING_CIRCUMFERENCE}
                    strokeDashoffset={ringOffset}
                    strokeLinecap="round"
                  />
                </svg>
                <div>
                  <p className="font-mono text-[13px] font-semibold tabular-nums">
                    {formattedCountdown}
                  </p>
                  <p className="text-[11px] text-on-surface-variant">
                    {isExpired ? "Ticket expired" : "Lock expires in"}
                  </p>
                </div>
              </div>
            </div>

            {isExpired && (
              <GuardrailAlert
                tone="warn"
                code="CONFIRMATION_EXPIRED"
                message="Your 5-minute confirmation lock expired. Refresh to generate a fresh ticket."
                action={
                  <button
                    type="button"
                    onClick={handleRefresh}
                    className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-surface-lowest border border-border-ink text-[12px] font-semibold cursor-pointer"
                  >
                    <RefreshCw className="w-3.5 h-3.5" />
                    Get fresh ticket
                  </button>
                }
              />
            )}

            <div className="space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-[15px]">{preview.restaurant_name}</span>
                <span className="font-mono text-[12px] text-on-surface-variant">
                  ETA {preview.eta_minutes} min
                </span>
              </div>

              <div className="border-y border-surface-high py-2.5 space-y-1.5 text-[14px]">
                {preview.items.map((line) => (
                  <div key={line.dish_id} className="flex justify-between gap-3">
                    <span className="truncate">
                      {line.qty} × {line.name}
                    </span>
                    <span className="font-mono tabular-nums shrink-0">
                      {formatPaise(line.line_total_paise)}
                    </span>
                  </div>
                ))}
                {preview.delivery_fee_paise > 0 && (
                  <div className="flex justify-between text-[12px] text-on-surface-variant">
                    <span>Delivery fee</span>
                    <span className="font-mono tabular-nums">
                      {formatPaise(preview.delivery_fee_paise)}
                    </span>
                  </div>
                )}
                {preview.discount_paise > 0 && (
                  <div className="flex justify-between text-[12px] text-secondary">
                    <span>Discount</span>
                    <span className="font-mono tabular-nums">
                      -{formatPaise(preview.discount_paise)}
                    </span>
                  </div>
                )}
              </div>

              <div className="flex items-end justify-between gap-4 pt-1">
                <div className="min-w-0">
                  <p className="text-[12px] text-on-surface-variant">Delivering to</p>
                  <p className="text-[14px] font-semibold truncate">
                    {preview.address_snapshot.address ||
                      preview.address_snapshot.city ||
                      "Default city pin"}
                  </p>
                </div>
                <div className="text-right shrink-0">
                  <p className="text-[12px] text-on-surface-variant">Total payable</p>
                  <p className="font-headline font-bold text-[28px] leading-8 tabular-nums">
                    {formatPaise(preview.total_paise)}
                  </p>
                </div>
              </div>
            </div>

            <div className="rounded-2xl bg-secondary-container text-on-secondary-container border border-secondary p-3.5 grid sm:grid-cols-2 gap-2 text-[13px] font-semibold">
              <div className="flex items-center gap-1.5">
                <CheckCircle2 className="w-4 h-4 shrink-0" />
                <span>
                  {profile?.allergens.length
                    ? `No ${profile.allergens.map(formatAllergenName).join(", ")}`
                    : "Allergen check passed"}
                </span>
              </div>
              <div className="flex items-center gap-1.5">
                <CheckCircle2 className="w-4 h-4 shrink-0" />
                <span>{DIET_LABEL[profile?.diet ?? "veg"]} verified</span>
              </div>
              <div className="flex items-center gap-1.5">
                <CheckCircle2 className="w-4 h-4 shrink-0" />
                <span>Restaurant open</span>
              </div>
              <div className="flex items-center gap-1.5">
                <CheckCircle2 className="w-4 h-4 shrink-0" />
                <span>
                  {preview.exceeds_budget ? "Above default budget" : "Within budget"}
                </span>
              </div>
            </div>

            <div className="flex items-center justify-between gap-3 rounded-xl bg-surface-low border border-outline-variant px-3.5 py-2.5 text-[13px]">
              <span className="inline-flex items-center gap-2 font-semibold">
                <Banknote className="w-4 h-4 text-secondary" />
                Cash on Delivery (COD)
              </span>
              <span className="text-[11px] font-mono text-on-surface-variant">
                Default checkout
              </span>
            </div>

            {preview.warnings.length > 0 && (
              <div className="space-y-1.5">
                {preview.warnings.map((warning) => (
                  <p
                    key={warning}
                    className="text-[12px] text-on-tertiary-container bg-tertiary-container border border-tertiary rounded-lg px-3 py-1.5"
                  >
                    {warning}
                  </p>
                ))}
              </div>
            )}

            {preview.requires_ack && (
              <div className="rounded-2xl bg-tertiary-container text-on-tertiary-container border-2 border-border-ink p-4 space-y-2.5">
                <div className="flex items-center gap-2 font-semibold text-[15px]">
                  <AlertTriangle className="w-5 h-5 shrink-0" />
                  <span>High-value order above ₹2,000</span>
                </div>
                <label className="flex items-center gap-2.5 cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={ackHighValue}
                    onChange={(e) => setAckHighValue(e.target.checked)}
                    className="w-4 h-4 rounded border-border-ink accent-primary cursor-pointer"
                  />
                  <span className="text-[13px] font-semibold">
                    I confirm this amount ({formatPaise(preview.total_paise)})
                  </span>
                </label>
              </div>
            )}

            <div className="flex items-center justify-end gap-3 pt-1">
              <button
                type="button"
                onClick={onClose}
                disabled={placing}
                className="px-5 py-2.5 rounded-full bg-surface-lowest border border-border-ink paper-card-sm text-[14px] font-semibold hover:bg-surface-low cursor-pointer disabled:opacity-50"
              >
                Edit cart
              </button>
              <button
                type="button"
                disabled={!canPlace}
                onClick={handlePlaceOrder}
                className={cn(
                  "inline-flex items-center gap-2 px-6 py-2.5 rounded-full bg-primary text-on-primary border-2 border-border-ink paper-card text-[14px] font-semibold cursor-pointer transition-opacity",
                  !canPlace && "opacity-50 cursor-not-allowed",
                )}
              >
                {placing ? (
                  <>
                    <Loader2 className="w-4 h-4 animate-spin" />
                    Placing order...
                  </>
                ) : (
                  "Yes, place order"
                )}
              </button>
            </div>
          </>
        )}
      </section>
    </div>
  );
}

export function OrderPreviewModal({ open, onClose }: OrderPreviewModalProps) {
  if (!open) return null;
  return <OrderPreviewDialogBody onClose={onClose} />;
}
