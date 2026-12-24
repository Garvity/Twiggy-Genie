import { ShieldCheck } from "lucide-react";
import { DIET_LABEL, formatAllergenName } from "@/lib/constants";
import { formatRupees } from "@/lib/money";
import type { DietLiteral } from "@/lib/types";

interface ProfilePreviewCardProps {
  name: string;
  email?: string | null;
  city: string;
  address: string;
  diet: DietLiteral;
  allergens: string[];
  budgetRupees: number;
  badgeText?: string;
}

export function ProfilePreviewCard({
  name,
  email,
  city,
  address,
  diet,
  allergens,
  budgetRupees,
  badgeText = "LIVE PREVIEW",
}: ProfilePreviewCardProps) {
  const initial = (name.trim()[0] || "T").toUpperCase();

  return (
    <aside className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card p-5 space-y-4 h-fit lg:sticky lg:top-24">
      <div className="flex items-center justify-between gap-2">
        <span className="text-[11px] font-bold tracking-wider uppercase text-on-surface-variant">
          {badgeText}
        </span>
        <span className="w-7 h-7 rounded-full bg-secondary-container text-secondary border border-secondary flex items-center justify-center">
          <ShieldCheck className="w-4 h-4" />
        </span>
      </div>

      <div className="flex items-center gap-3 pb-3 border-b border-outline-variant">
        <span className="w-12 h-12 rounded-full bg-tertiary-container text-on-surface border-[1.5px] border-border-ink font-headline text-[22px] font-semibold flex items-center justify-center shrink-0">
          {initial}
        </span>
        <div className="min-w-0">
          <p className="font-headline font-semibold text-[18px] leading-6 truncate">
            {name.trim() || "Your name"}
          </p>
          <p className="text-[12px] text-on-surface-variant truncate">
            {email || "Twiggy member"}
          </p>
        </div>
      </div>

      <div className="space-y-2.5 text-[13px]">
        <div className="flex items-center justify-between gap-2">
          <span className="text-on-surface-variant">Dietary lock</span>
          <span className="px-2 py-0.5 rounded bg-secondary-container text-on-secondary-container border border-secondary font-mono text-[11px] font-bold uppercase">
            {DIET_LABEL[diet]}
          </span>
        </div>

        <div className="space-y-1">
          <span className="text-on-surface-variant block">Blocked allergens</span>
          {allergens.length > 0 ? (
            <div className="flex flex-wrap gap-1.5">
              {allergens.map((a) => (
                <span
                  key={a}
                  className="px-2 py-0.5 rounded bg-error-container text-on-error-container border border-error/40 text-[11px] font-bold uppercase"
                >
                  No {formatAllergenName(a)}
                </span>
              ))}
            </div>
          ) : (
            <span className="text-[12px] font-medium text-on-surface-variant">
              None selected
            </span>
          )}
        </div>

        <div className="flex items-center justify-between gap-2">
          <span className="text-on-surface-variant">Default budget</span>
          <span className="font-mono font-medium tabular-nums">
            {formatRupees(budgetRupees)}
          </span>
        </div>

        <div className="pt-2 border-t border-outline-variant space-y-1">
          <span className="text-[11px] font-bold tracking-wider uppercase text-on-surface-variant block">
            Delivery pin · {city}
          </span>
          <p className="text-[12px] leading-5 rounded-xl bg-surface-low border border-outline-variant px-3 py-2 text-on-surface">
            {address.trim() || `Add your street address in ${city}`}
          </p>
        </div>
      </div>
    </aside>
  );
}
