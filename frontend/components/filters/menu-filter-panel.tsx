"use client";

import { CUISINE_OPTIONS, DIET_OPTIONS, SPICE_LEVELS } from "@/lib/constants";
import { rupeesToPaise } from "@/lib/money";
import type { DietLiteral, DishOut } from "@/lib/types";
import { cn } from "@/lib/utils";

export interface AvailabilityOption {
  id: string;
  label: string;
}

interface SpiceLevelSliderProps {
  value: number | null;
  onChange: (value: number | null) => void;
  idPrefix?: string;
}

/** Shared 0-5 spice level slider with an explicit Any (no restriction) toggle. */
export function SpiceLevelSlider({
  value,
  onChange,
  idPrefix = "filter",
}: SpiceLevelSliderProps) {
  const inputId = `${idPrefix}-spice-level`;
  const activeLabel = value === null ? "Any" : SPICE_LEVELS[value].label;

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between gap-2 min-h-[24px] text-[11px] font-bold uppercase tracking-wider text-on-surface-variant">
        <label htmlFor={inputId}>Spice level (0–5)</label>
        <div className="flex items-center gap-1.5">
          <span className="font-mono text-on-surface normal-case">{activeLabel}</span>
          <button
            type="button"
            onClick={() => onChange(null)}
            aria-pressed={value === null}
            className={cn(
              "px-2 py-0.5 rounded-full border text-[10px] font-semibold normal-case cursor-pointer transition-colors",
              value === null
                ? "bg-on-surface text-surface border-border-ink"
                : "bg-surface-low text-on-surface border-outline-variant hover:border-border-ink",
            )}
          >
            Any
          </button>
        </div>
      </div>

      <input
        id={inputId}
        type="range"
        min={0}
        max={5}
        step={1}
        value={value ?? 0}
        aria-label="Spice level slider from 0 to 5"
        aria-valuetext={activeLabel}
        onChange={(e) => onChange(Number(e.target.value))}
        onClick={(e) => {
          if (value === null) {
            onChange(Number(e.currentTarget.value));
          }
        }}
        className={cn(
          "w-full accent-primary cursor-pointer",
          value === null && "opacity-60",
        )}
      />

      <div
        className="flex justify-between px-0.5 font-mono text-[10px] text-on-surface-variant select-none"
        aria-hidden="true"
      >
        {SPICE_LEVELS.map((opt) => (
          <span
            key={opt.value}
            className={cn(
              value === opt.value && "font-bold text-on-surface",
            )}
          >
            {opt.value}
          </span>
        ))}
      </div>
    </div>
  );
}

interface MenuFilterPanelProps {
  idPrefix: string;
  availabilityOptions: readonly AvailabilityOption[];
  availability: string;
  onAvailabilityChange: (next: string) => void;
  diet: DietLiteral;
  onDietChange: (next: DietLiteral) => void;
  dietNote: string;
  showCuisine?: boolean;
  cuisine?: string;
  onCuisineChange?: (next: string) => void;
  spiceLevel: number | null;
  onSpiceLevelChange: (next: number | null) => void;
  maxPriceRupees: number;
  onMaxPriceChange: (next: number) => void;
  maxEta: number | undefined;
  onMaxEtaChange: (next: number | undefined) => void;
  minRating: number | undefined;
  onMinRatingChange: (next: number | undefined) => void;
}

/** Shared expanded filter panel reused by both Browse and Restaurant Menu views. */
export function MenuFilterPanel({
  idPrefix,
  availabilityOptions,
  availability,
  onAvailabilityChange,
  diet,
  onDietChange,
  dietNote,
  showCuisine = false,
  cuisine = "",
  onCuisineChange,
  spiceLevel,
  onSpiceLevelChange,
  maxPriceRupees,
  onMaxPriceChange,
  maxEta,
  onMaxEtaChange,
  minRating,
  onMinRatingChange,
}: MenuFilterPanelProps) {
  return (
    <div className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card p-5 space-y-5">
      <div className="grid sm:grid-cols-2 gap-5 pb-4 border-b border-outline-variant">
        <div className="space-y-2">
          <span className="text-[11px] font-bold uppercase tracking-wider text-on-surface-variant block">
            Availability
          </span>
          <div className="flex flex-wrap gap-2">
            {availabilityOptions.map((opt) => {
              const active = availability === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => onAvailabilityChange(active ? "all" : opt.id)}
                  className={cn(
                    "px-4 py-1.5 rounded-full border text-[13px] font-semibold cursor-pointer transition-colors",
                    active
                      ? "bg-on-surface text-surface border-border-ink"
                      : "bg-surface-low border-outline-variant hover:border-border-ink",
                  )}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>
        </div>

        <div className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-[11px] font-bold uppercase tracking-wider text-on-surface-variant">
              Dietary Preference
            </span>
            <span className="text-[11px] text-on-surface-variant">{dietNote}</span>
          </div>
          <div className="flex flex-wrap gap-2">
            {DIET_OPTIONS.map((opt) => {
              const active = diet === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => onDietChange(opt.id)}
                  className={cn(
                    "px-3.5 py-1.5 rounded-full border text-[13px] font-semibold cursor-pointer transition-colors",
                    active
                      ? "bg-secondary text-on-secondary border-border-ink"
                      : "bg-surface-low border-outline-variant hover:border-border-ink",
                  )}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>
        </div>
      </div>

      <div
        className={cn(
          "grid sm:grid-cols-2 gap-5",
          showCuisine ? "lg:grid-cols-4" : "lg:grid-cols-3",
        )}
      >
        {showCuisine && onCuisineChange && (
          <div className="space-y-2">
            <label
              htmlFor={`${idPrefix}-cuisine`}
              className="text-[11px] font-bold uppercase tracking-wider text-on-surface-variant block"
            >
              Cuisine
            </label>
            <select
              id={`${idPrefix}-cuisine`}
              value={cuisine}
              onChange={(e) => onCuisineChange(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-surface-low border border-border-ink text-[13px]"
            >
              <option value="">All cuisines</option>
              {CUISINE_OPTIONS.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>
        )}

        <SpiceLevelSlider
          idPrefix={idPrefix}
          value={spiceLevel}
          onChange={onSpiceLevelChange}
        />

        <div className="space-y-2">
          <div className="flex items-center justify-between min-h-[24px] text-[11px] font-bold uppercase tracking-wider text-on-surface-variant">
            <label htmlFor={`${idPrefix}-max-price`}>Max dish price</label>
            <span className="font-mono text-on-surface">
              {maxPriceRupees >= 600 ? "Any" : `₹${maxPriceRupees}`}
            </span>
          </div>
          <input
            id={`${idPrefix}-max-price`}
            type="range"
            min={100}
            max={600}
            step={25}
            value={maxPriceRupees}
            onChange={(e) => onMaxPriceChange(Number(e.target.value))}
            className="w-full accent-primary cursor-pointer"
          />
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div className="space-y-2">
            <label
              htmlFor={`${idPrefix}-max-eta`}
              className="text-[11px] font-bold uppercase tracking-wider text-on-surface-variant block"
            >
              Max ETA
            </label>
            <select
              id={`${idPrefix}-max-eta`}
              value={maxEta ?? ""}
              onChange={(e) =>
                onMaxEtaChange(e.target.value ? Number(e.target.value) : undefined)
              }
              className="w-full px-2.5 py-2 rounded-lg bg-surface-low border border-border-ink text-[12px]"
            >
              <option value="">Any</option>
              <option value="25">≤ 25 min</option>
              <option value="30">≤ 30 min</option>
              <option value="45">≤ 45 min</option>
            </select>
          </div>
          <div className="space-y-2">
            <label
              htmlFor={`${idPrefix}-min-rating`}
              className="text-[11px] font-bold uppercase tracking-wider text-on-surface-variant block"
            >
              Min rating
            </label>
            <select
              id={`${idPrefix}-min-rating`}
              value={minRating ?? ""}
              onChange={(e) =>
                onMinRatingChange(e.target.value ? Number(e.target.value) : undefined)
              }
              className="w-full px-2.5 py-2 rounded-lg bg-surface-low border border-border-ink text-[12px]"
            >
              <option value="">Any</option>
              <option value="3.5">3.5+</option>
              <option value="4">4.0+</option>
              <option value="4.5">4.5+</option>
            </select>
          </div>
        </div>
      </div>
    </div>
  );
}

export interface DishFilterCriteria {
  availability: "all" | "available" | "unavailable";
  diet: DietLiteral;
  spiceLevel: number | null;
  maxPriceRupees: number;
  maxEta: number | undefined;
  minRating: number | undefined;
}

function dishMatchesDiet(dish: DishOut, diet: DietLiteral): boolean {
  const dc = dish.diet_class.toLowerCase();
  if (diet === "any" || diet === "nonveg") return true;
  if (diet === "jain") return dish.jain_friendly && (dc === "veg" || dc === "jain");
  if (diet === "veg") return dc === "veg" || dc === "jain";
  if (diet === "eggetarian") {
    return dc === "veg" || dc === "jain" || dc === "egg" || dc === "eggetarian";
  }
  return true;
}

/**
 * Apply Browse-equivalent temporary filters to a restaurant's already safety-filtered dishes.
 * Never relaxes backend allergen/diet locks and never modifies the user's saved Profile.
 */
export function filterRestaurantDishes(
  dishes: DishOut[],
  restaurantEtaMinutes: number | null,
  filters: DishFilterCriteria,
): DishOut[] {
  const maxPricePaise =
    filters.maxPriceRupees < 600 ? rupeesToPaise(filters.maxPriceRupees) : null;

  const availableDishes = dishes.filter((d) => d.available);
  const minPrep =
    availableDishes.length > 0
      ? Math.min(...availableDishes.map((d) => d.prep_minutes))
      : dishes.length > 0
        ? Math.min(...dishes.map((d) => d.prep_minutes))
        : 0;
  const travelMinutes =
    restaurantEtaMinutes !== null ? Math.max(0, restaurantEtaMinutes - minPrep) : 0;

  return dishes.filter((dish) => {
    if (filters.availability === "available" && !dish.available) return false;
    if (filters.availability === "unavailable" && dish.available) return false;
    if (!dishMatchesDiet(dish, filters.diet)) return false;
    if (filters.spiceLevel !== null && dish.spice_level !== filters.spiceLevel) return false;
    if (maxPricePaise !== null && dish.price_paise > maxPricePaise) return false;
    if (filters.minRating !== undefined && dish.rating < filters.minRating) return false;
    if (filters.maxEta !== undefined) {
      const dishEta = dish.prep_minutes + travelMinutes;
      if (dishEta > filters.maxEta) return false;
    }
    return true;
  });
}
