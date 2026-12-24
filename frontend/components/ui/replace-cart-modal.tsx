"use client";

import { useEffect } from "react";
import { AlertTriangle, X } from "lucide-react";

interface ReplaceCartModalProps {
  open: boolean;
  currentRestaurant?: string | null;
  newRestaurant?: string | null;
  dishName?: string | null;
  isSubmitting?: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}

export function ReplaceCartModal({
  open,
  currentRestaurant,
  newRestaurant,
  dishName,
  isSubmitting = false,
  onCancel,
  onConfirm,
}: ReplaceCartModalProps) {
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !isSubmitting) {
        onCancel();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, isSubmitting, onCancel]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="replace-cart-title"
      onClick={(e) => {
        if (e.target === e.currentTarget && !isSubmitting) onCancel();
      }}
    >
      <div className="w-full max-w-md rounded-2xl bg-surface-lowest border-2 border-border-ink paper-card p-6 space-y-4">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <span className="w-9 h-9 rounded-lg bg-tertiary-container text-on-tertiary-container border border-border-ink flex items-center justify-center shrink-0">
              <AlertTriangle className="w-5 h-5" />
            </span>
            <h2 id="replace-cart-title" className="font-headline text-[22px] leading-7 font-semibold">
              Replace active cart?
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
          Twiggy keeps one active kitchen per cart. Your current cart has items from{" "}
          <span className="font-semibold text-on-surface">
            {currentRestaurant ?? "another restaurant"}
          </span>
          . Clear it and add{" "}
          <span className="font-semibold text-on-surface">{dishName ?? "this dish"}</span>
          {newRestaurant ? (
            <>
              {" "}
              from <span className="font-semibold text-on-surface">{newRestaurant}</span>
            </>
          ) : null}
          ?
        </p>

        <div className="flex items-center justify-end gap-3 pt-2">
          <button
            type="button"
            onClick={onCancel}
            disabled={isSubmitting}
            className="px-5 py-2.5 rounded-full bg-surface-lowest text-on-surface border border-border-ink paper-card-sm text-[14px] font-semibold hover:bg-surface-low cursor-pointer disabled:opacity-50"
          >
            Keep current cart
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={isSubmitting}
            className="px-5 py-2.5 rounded-full bg-primary text-on-primary border-2 border-border-ink paper-card text-[14px] font-semibold hover:opacity-95 cursor-pointer disabled:opacity-50"
          >
            {isSubmitting ? "Replacing..." : "Replace cart"}
          </button>
        </div>
      </div>
    </div>
  );
}
