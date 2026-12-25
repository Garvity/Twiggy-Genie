import { Flame, Leaf, ShieldCheck } from "lucide-react";
import { cn } from "@/lib/utils";

export function DietDot({
  dietClass,
  size = "md",
  className,
}: {
  dietClass: string;
  size?: "sm" | "md";
  className?: string;
}) {
  const normalized = dietClass.toLowerCase();
  const isVeg = normalized === "veg" || normalized === "jain";
  const isEgg = normalized === "egg" || normalized === "eggetarian";

  const colorClass = isVeg
    ? "border-secondary text-secondary"
    : isEgg
      ? "border-tertiary text-tertiary"
      : "border-primary text-primary";

  const dotBg = isVeg ? "bg-secondary" : isEgg ? "bg-tertiary" : "bg-primary";
  const box = size === "sm" ? "w-3.5 h-3.5" : "w-4 h-4";
  const dot = size === "sm" ? "w-1.5 h-1.5" : "w-2 h-2";

  return (
    <span
      title={isVeg ? "Vegetarian" : isEgg ? "Contains egg" : "Non-vegetarian"}
      aria-label={isVeg ? "Vegetarian" : isEgg ? "Contains egg" : "Non-vegetarian"}
      className={cn(
        box,
        colorClass,
        "inline-flex items-center justify-center rounded-[3px] border-[1.5px] bg-surface-lowest shrink-0",
        className,
      )}
    >
      <span className={cn(dot, dotBg, "rounded-full")} />
    </span>
  );
}

export function SpiceMeter({ level, max = 5 }: { level: number; max?: number }) {
  const clamped = Math.max(0, Math.min(max, Math.round(level)));
  return (
    <span
      className="inline-flex items-center gap-0.5"
      title={`Spice level ${clamped} of ${max}`}
      aria-label={`Spice level ${clamped} of ${max}`}
    >
      {Array.from({ length: max }).map((_, idx) => (
        <Flame
          key={idx}
          className={cn(
            "w-3.5 h-3.5",
            idx < clamped ? "text-primary fill-primary/25" : "text-outline-variant",
          )}
          strokeWidth={2}
        />
      ))}
      <span className="ml-1 font-mono text-[10px] font-medium text-on-surface-variant tabular-nums">
        {clamped}/{max}
      </span>
    </span>
  );
}

export function SafetyChip({
  label = "Safe for you",
  variant = "safe",
  className,
}: {
  label?: string;
  variant?: "safe" | "jain" | "warn";
  className?: string;
}) {
  const styles =
    variant === "warn"
      ? "bg-tertiary-container text-on-tertiary-container border-tertiary"
      : "bg-secondary-container text-on-secondary-container border-secondary";

  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[11px] font-bold tracking-wide whitespace-nowrap",
        styles,
        className,
      )}
    >
      {variant === "jain" ? (
        <Leaf className="w-3 h-3" strokeWidth={2.4} />
      ) : (
        <ShieldCheck className="w-3 h-3" strokeWidth={2.4} />
      )}
      {label}
    </span>
  );
}
