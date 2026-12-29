"use client";

import { AlertTriangle, X } from "lucide-react";
import { useDialogFocus } from "@/components/hooks/use-dialog-focus";

interface CancelOrderModalProps {
  open: boolean;
  restaurantName?: string | null;
  isSubmitting?: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}

function CancelOrderModalBody({
  restaurantName,
  isSubmitting = false,
  onCancel,
  onConfirm,
}: Omit<CancelOrderModalProps, "open">) {
  const dialogRef = useDialogFocus<HTMLDivElement>(onCancel, isSubmitting);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="cancel-order-title"
      onClick={(e) => {
        if (e.target === e.currentTarget && !isSubmitting) onCancel();
      }}
    >
      <div
        ref={dialogRef}
        tabIndex={-1}
        className="w-full max-w-md rounded-2xl bg-surface-lowest border-2 border-border-ink paper-card p-6 space-y-4 focus:outline-none"
      >
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <span className="w-9 h-9 rounded-lg bg-error-container text-on-error-container border border-border-ink flex items-center justify-center shrink-0">
              <AlertTriangle className="w-5 h-5" />
            </span>
            <h2
              id="cancel-order-title"
              className="font-headline text-[22px] leading-7 font-semibold"
            >
              Cancel this order?
            </h2>
          </div>
          <button
            type="button"
            onClick={onCancel}
            disabled={isSubmitting}
            aria-label="Close dialog"
            className="p-1.5 rounded-full border border-transparent hover:border-border-ink hover:bg-surface-low cursor-pointer disabled:opacity-50"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <p className="text-[14px] leading-5 text-on-surface-variant">
          {restaurantName ? (
            <>
              Your order from{" "}
              <span className="font-semibold text-on-surface">{restaurantName}</span>{" "}
              will be cancelled.
            </>
          ) : (
            "Your order will be cancelled."
          )}{" "}
          This cannot be undone, and cancellation is only possible before preparation
          starts.
        </p>

        <div className="flex items-center justify-end gap-2.5 pt-1">
          <button
            type="button"
            onClick={onCancel}
            disabled={isSubmitting}
            className="px-4 py-2 rounded-full bg-surface-lowest border border-outline-variant text-[13px] font-semibold hover:bg-surface-low cursor-pointer disabled:opacity-50"
          >
            Keep order
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={isSubmitting}
            className="px-5 py-2 rounded-full bg-error-container text-on-error-container border border-error text-[13px] font-semibold hover:opacity-90 cursor-pointer disabled:opacity-50"
          >
            {isSubmitting ? "Cancelling..." : "Yes, cancel order"}
          </button>
        </div>
      </div>
    </div>
  );
}

export function CancelOrderModal({ open, ...props }: CancelOrderModalProps) {
  if (!open) return null;
  return <CancelOrderModalBody {...props} />;
}
