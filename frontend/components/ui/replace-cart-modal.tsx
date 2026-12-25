"use client";

import { AlertTriangle, Plus, ShoppingBag, X } from "lucide-react";
import { useDialogFocus } from "@/components/hooks/use-dialog-focus";

interface ReplaceCartModalProps {
  open: boolean;
  mode?: "replace" | "same-restaurant-choice";
  currentRestaurant?: string | null;
  newRestaurant?: string | null;
  dishName?: string | null;
  isSubmitting?: boolean;
  onCancel: () => void;
  onConfirm: () => void;
  onAddAlongside?: () => void;
}

function ReplaceCartModalBody({
  mode = "replace",
  currentRestaurant,
  newRestaurant,
  dishName,
  isSubmitting = false,
  onCancel,
  onConfirm,
  onAddAlongside,
}: Omit<ReplaceCartModalProps, "open">) {
  const dialogRef = useDialogFocus<HTMLDivElement>(onCancel, isSubmitting);
  const isSameRestaurantChoice = mode === "same-restaurant-choice";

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
      <div
        ref={dialogRef}
        tabIndex={-1}
        className="w-full max-w-md rounded-2xl bg-surface-lowest border-2 border-border-ink paper-card p-6 space-y-4 focus:outline-none"
      >
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <span className="w-9 h-9 rounded-lg bg-tertiary-container text-on-tertiary-container border border-border-ink flex items-center justify-center shrink-0">
              {isSameRestaurantChoice ? (
                <ShoppingBag className="w-5 h-5" />
              ) : (
                <AlertTriangle className="w-5 h-5" />
              )}
            </span>
            <h2
              id="replace-cart-title"
              className="font-headline text-[22px] leading-7 font-semibold"
            >
              {isSameRestaurantChoice ? "Add to existing cart?" : "Replace active cart?"}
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

        {isSameRestaurantChoice ? (
          <p className="text-[14px] leading-5 text-on-surface-variant">
            You already have items from{" "}
            <span className="font-semibold text-on-surface">
              {currentRestaurant ?? "this restaurant"}
            </span>{" "}
            in your cart. Would you like to add{" "}
            <span className="font-semibold text-on-surface">{dishName ?? "this dish"}</span>{" "}
            alongside them, or replace your existing cart with it?
          </p>
        ) : (
          <p className="text-[14px] leading-5 text-on-surface-variant">
            Only items from one restaurant can be ordered at a time. Your current cart has
            items from{" "}
            <span className="font-semibold text-on-surface">
              {currentRestaurant ?? "another restaurant"}
            </span>
            . Replace it and add{" "}
            <span className="font-semibold text-on-surface">{dishName ?? "this dish"}</span>
            {newRestaurant ? (
              <>
                {" "}
                from <span className="font-semibold text-on-surface">{newRestaurant}</span>
              </>
            ) : null}
            ?
          </p>
        )}

        <div className="flex flex-wrap items-center justify-end gap-2.5 pt-2">
          {isSameRestaurantChoice ? (
            <>
              <button
                type="button"
                onClick={onConfirm}
                disabled={isSubmitting}
                className="px-4 py-2.5 rounded-full bg-surface-lowest text-on-surface border border-border-ink paper-card-sm text-[13px] font-semibold hover:bg-error-container hover:text-on-error-container cursor-pointer disabled:opacity-50"
              >
                {isSubmitting ? "Replacing..." : "Replace existing cart"}
              </button>
              <button
                type="button"
                onClick={onAddAlongside}
                disabled={isSubmitting}
                className="inline-flex items-center gap-1.5 px-5 py-2.5 rounded-full bg-primary text-on-primary border-2 border-border-ink paper-card text-[13px] font-semibold hover:opacity-95 cursor-pointer disabled:opacity-50"
              >
                <Plus className="w-4 h-4" />
                {isSubmitting ? "Adding..." : "Add alongside"}
              </button>
            </>
          ) : (
            <>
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
            </>
          )}
        </div>
      </div>
    </div>
  );
}

export function ReplaceCartModal(props: ReplaceCartModalProps) {
  if (!props.open) return null;
  return <ReplaceCartModalBody {...props} />;
}
