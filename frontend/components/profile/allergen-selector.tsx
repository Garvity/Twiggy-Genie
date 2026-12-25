"use client";

import { useState } from "react";
import { Plus, X } from "lucide-react";
import { CANONICAL_ALLERGENS, formatAllergenName } from "@/lib/constants";
import { cn } from "@/lib/utils";

interface AllergenSelectorProps {
  selected: string[];
  onChange: (next: string[]) => void;
  disabled?: boolean;
}

const CANONICAL_IDS = new Set(CANONICAL_ALLERGENS.map((a) => a.id));

export function AllergenSelector({
  selected,
  onChange,
  disabled = false,
}: AllergenSelectorProps) {
  const [otherOpen, setOtherOpen] = useState(false);
  const [otherDraft, setOtherDraft] = useState("");
  const [otherError, setOtherError] = useState<string | null>(null);

  const customAllergens = selected.filter((id) => !CANONICAL_IDS.has(id));

  const toggleCanonical = (id: string) => {
    const next = selected.includes(id)
      ? selected.filter((item) => item !== id)
      : [...selected, id];
    onChange(next);
  };

  const removeCustom = (id: string) => {
    onChange(selected.filter((item) => item !== id));
  };

  const handleApplyOther = () => {
    const parts = otherDraft
      .split(",")
      .map((p) => p.trim().toLowerCase().replace(/\s+/g, "_"))
      .filter(Boolean);
    if (parts.length === 0) {
      setOtherError("Enter an allergy before clicking Apply.");
      return;
    }
    const merged = Array.from(new Set([...selected, ...parts]));
    onChange(merged);
    setOtherDraft("");
    setOtherError(null);
    setOtherOpen(false);
  };

  const handleCancelOther = () => {
    setOtherDraft("");
    setOtherError(null);
    setOtherOpen(false);
  };

  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
        {CANONICAL_ALLERGENS.map((item) => {
          const active = selected.includes(item.id);
          return (
            <button
              key={item.id}
              type="button"
              disabled={disabled}
              onClick={() => toggleCanonical(item.id)}
              className={cn(
                "px-3 py-2.5 rounded-lg border text-left transition-all cursor-pointer disabled:opacity-60",
                active
                  ? "bg-error-container text-on-error-container border-error paper-card-sm"
                  : "bg-surface-low text-on-surface border-outline-variant hover:border-border-ink",
              )}
            >
              <span className="text-[13px] font-semibold block">{item.label}</span>
              <span className="text-[10px] opacity-75 block truncate">
                {item.examples}
              </span>
            </button>
          );
        })}

        <button
          type="button"
          disabled={disabled}
          aria-expanded={otherOpen}
          onClick={() => {
            setOtherError(null);
            setOtherOpen(true);
          }}
          className={cn(
            "px-3 py-2.5 rounded-lg border text-left transition-all cursor-pointer disabled:opacity-60",
            otherOpen || customAllergens.length > 0
              ? "bg-error-container text-on-error-container border-error paper-card-sm"
              : "bg-surface-low text-on-surface border-outline-variant hover:border-border-ink",
          )}
        >
          <span className="text-[13px] font-semibold flex items-center gap-1">
            <Plus className="w-3.5 h-3.5" />
            Other
          </span>
          <span className="text-[10px] opacity-75 block truncate">
            Add custom allergy
          </span>
        </button>
      </div>

      {otherOpen && (
        <div className="rounded-xl bg-surface-low border-[1.5px] border-border-ink p-3.5 space-y-2.5">
          <label
            htmlFor="other-allergen-input"
            className="text-[12px] font-semibold text-on-surface block"
          >
            Specify additional allergies (comma-separated for multiple)
          </label>
          <input
            id="other-allergen-input"
            type="text"
            autoFocus
            value={otherDraft}
            disabled={disabled}
            onChange={(e) => {
              setOtherError(null);
              setOtherDraft(e.target.value);
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                handleApplyOther();
              } else if (e.key === "Escape") {
                handleCancelOther();
              }
            }}
            placeholder="e.g. sesame, mustard"
            className="w-full px-3 py-2 rounded-lg bg-surface-lowest border-[1.5px] border-border-ink text-[14px] focus:outline-none focus:ring-2 focus:ring-primary/40"
          />
          {otherError && (
            <p className="text-[12px] font-semibold text-error">{otherError}</p>
          )}
          <div className="flex items-center justify-end gap-2">
            <button
              type="button"
              disabled={disabled}
              onClick={handleCancelOther}
              className="px-4 py-1.5 rounded-full bg-surface-lowest border border-border-ink text-[12px] font-semibold hover:bg-surface-container cursor-pointer disabled:opacity-50"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={disabled}
              onClick={handleApplyOther}
              className="px-4 py-1.5 rounded-full bg-primary text-on-primary border border-border-ink paper-card-sm text-[12px] font-semibold hover:opacity-95 cursor-pointer disabled:opacity-50"
            >
              Apply
            </button>
          </div>
        </div>
      )}

      {customAllergens.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] font-bold uppercase tracking-wide text-on-surface-variant mr-1">
            Custom blocked:
          </span>
          {customAllergens.map((item) => (
            <span
              key={item}
              className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-error-container text-on-error-container border border-error text-[12px] font-semibold"
            >
              No {formatAllergenName(item)}
              <button
                type="button"
                disabled={disabled}
                onClick={() => removeCustom(item)}
                aria-label={`Remove ${item} allergy`}
                className="hover:opacity-75 cursor-pointer"
              >
                <X className="w-3 h-3" />
              </button>
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
