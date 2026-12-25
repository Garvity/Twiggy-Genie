"use client";

import { useEffect, useState } from "react";
import { Loader2, ThumbsDown, ThumbsUp, X } from "lucide-react";

interface FeedbackModalProps {
  open: boolean;
  rating: 1 | -1 | null;
  submitting?: boolean;
  error?: string | null;
  onCancel: () => void;
  onSubmit: (reason: string) => void;
}

function FeedbackModalBody({
  rating,
  submitting = false,
  error,
  onCancel,
  onSubmit,
}: {
  rating: 1 | -1;
  submitting?: boolean;
  error?: string | null;
  onCancel: () => void;
  onSubmit: (reason: string) => void;
}) {
  const [reason, setReason] = useState("");

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !submitting) onCancel();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [submitting, onCancel]);

  const isPositive = rating === 1;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55 backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="genie-feedback-title"
      onClick={(e) => {
        if (e.target === e.currentTarget && !submitting) onCancel();
      }}
    >
      <div className="w-full max-w-md rounded-2xl bg-surface-lowest border-2 border-border-ink paper-card p-6 space-y-4">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <span
              className={
                isPositive
                  ? "w-9 h-9 rounded-xl bg-secondary-container text-secondary border border-secondary flex items-center justify-center shrink-0"
                  : "w-9 h-9 rounded-xl bg-error-container text-error border border-error flex items-center justify-center shrink-0"
              }
            >
              {isPositive ? (
                <ThumbsUp className="w-4 h-4" />
              ) : (
                <ThumbsDown className="w-4 h-4" />
              )}
            </span>
            <h2
              id="genie-feedback-title"
              className="font-headline font-semibold text-[22px] leading-7"
            >
              {isPositive ? "Give your positive feedback" : "Give your negative feedback"}
            </h2>
          </div>
          <button
            type="button"
            onClick={onCancel}
            disabled={submitting}
            aria-label="Close feedback modal"
            className="p-1.5 rounded-full hover:bg-surface-low cursor-pointer disabled:opacity-50"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <p className="text-[13px] text-on-surface-variant">
          {isPositive
            ? "Tell us what worked well with this reply (optional)."
            : "Tell us what could be better so we can improve Genie (optional)."}
        </p>

        <textarea
          rows={3}
          maxLength={1000}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          disabled={submitting}
          placeholder={
            isPositive
              ? "e.g. Fast suggestions and nailed my spice & budget rules"
              : "e.g. Suggested a dish that wasn't spicy enough"
          }
          className="w-full px-3.5 py-2.5 rounded-xl bg-surface-low border-[1.5px] border-border-ink text-[14px] focus:outline-none focus:ring-2 focus:ring-primary/40 disabled:opacity-60"
        />

        {error && (
          <p className="text-[12px] font-semibold text-error bg-error-container border border-error rounded-lg px-3 py-2">
            {error}
          </p>
        )}

        <div className="flex items-center justify-end gap-2.5 pt-1">
          <button
            type="button"
            onClick={onCancel}
            disabled={submitting}
            className="px-4 py-2 rounded-full bg-surface-lowest border border-border-ink paper-card-sm text-[13px] font-semibold hover:bg-surface-low cursor-pointer disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={() => onSubmit(reason.trim())}
            disabled={submitting}
            className="inline-flex items-center gap-1.5 px-5 py-2 rounded-full bg-primary text-on-primary border-2 border-border-ink paper-card-sm text-[13px] font-semibold hover:opacity-95 cursor-pointer disabled:opacity-50"
          >
            {submitting && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
            Submit
          </button>
        </div>
      </div>
    </div>
  );
}

export function FeedbackModal({
  open,
  rating,
  submitting,
  error,
  onCancel,
  onSubmit,
}: FeedbackModalProps) {
  if (!open || rating === null) return null;
  return (
    <FeedbackModalBody
      key={rating}
      rating={rating}
      submitting={submitting}
      error={error}
      onCancel={onCancel}
      onSubmit={onSubmit}
    />
  );
}
