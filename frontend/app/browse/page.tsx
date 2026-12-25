"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  Clock,
  MapPin,
  Plus,
  Search,
  ShieldCheck,
  SlidersHorizontal,
  Star,
} from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { useAddToCart, useCart } from "@/components/hooks/use-cart";
import { useAuth } from "@/components/providers/auth-provider";
import { DishImage } from "@/components/ui/dish-image";
import { GuardrailAlert } from "@/components/ui/guardrail-alert";
import { ProfileRequiredBanner } from "@/components/ui/profile-required-banner";
import { ReplaceCartModal } from "@/components/ui/replace-cart-modal";
import { RequireAuth } from "@/components/ui/require-auth";
import { DietDot, SafetyChip, SpiceMeter } from "@/components/ui/safety-badges";
import { api } from "@/lib/api";
import {
  CUISINE_OPTIONS,
  DIET_LABEL,
  DIET_OPTIONS,
  formatAllergenName,
  isSameCity,
  SPICE_LEVELS,
  SUPPORTED_CITIES,
} from "@/lib/constants";
import { isApiError } from "@/lib/errors";
import { formatPaise, rupeesToPaise } from "@/lib/money";
import type { DietLiteral, DishOut } from "@/lib/types";
import { cn } from "@/lib/utils";

function BrowseContent() {
  const { profile } = useAuth();
  const { data: cart } = useCart();
  const addToCart = useAddToCart();

  const profileIncomplete = Boolean(
    profile && profile.profile_complete === false && !profile.is_eval,
  );
  const [city, setCity] = useState<string>(profile?.city || "");
  const [queryText, setQueryText] = useState("");
  const [filtersOpen, setFiltersOpen] = useState(false);

  const [cuisine, setCuisine] = useState<string>("");
  const [maxPriceRupees, setMaxPriceRupees] = useState<number>(600);
  const [maxEta, setMaxEta] = useState<number | undefined>(undefined);
  const [minRating, setMinRating] = useState<number | undefined>(undefined);
  const [spiceLevel, setSpiceLevel] = useState<number | null>(null);
  const [availabilityFilter, setAvailabilityFilter] = useState<"all" | "open" | "closed">("all");
  // Browse-only dietary preference filter; defaults from saved Profile, never overwrites it.
  const [browseDiet, setBrowseDiet] = useState<DietLiteral>(profile?.diet ?? "veg");

  const [alert, setAlert] = useState<{ code?: string; message: string } | null>(null);
  const [pendingReplace, setPendingReplace] = useState<{
    dish: DishOut;
    restaurantName: string;
  } | null>(null);
  const [addedDishId, setAddedDishId] = useState<string | null>(null);

  const searchParams = useMemo(
    () => ({
      city: city || profile?.city || undefined,
      q: queryText.trim() || undefined,
      cuisine: cuisine || undefined,
      max_price_paise: maxPriceRupees < 600 ? rupeesToPaise(maxPriceRupees) : undefined,
      max_eta_minutes: maxEta,
      min_rating: minRating,
      min_spice: spiceLevel !== null ? spiceLevel : undefined,
      max_spice: spiceLevel !== null ? spiceLevel : undefined,
      open_only: availabilityFilter === "open" ? true : undefined,
      closed_only: availabilityFilter === "closed" ? true : undefined,
      diet: browseDiet,
      limit: 36,
    }),
    [
      city,
      profile?.city,
      queryText,
      cuisine,
      maxPriceRupees,
      maxEta,
      minRating,
      spiceLevel,
      availabilityFilter,
      browseDiet,
    ],
  );

  const safetyKey = profile
    ? `${profile.id}:${profile.diet}:${[...profile.allergens].sort().join(",")}`
    : "";

  const { data, isLoading, error } = useQuery({
    queryKey: ["restaurants", safetyKey, searchParams],
    queryFn: () => api.searchRestaurants(searchParams),
    enabled: Boolean(profile) && !profileIncomplete,
  });

  const dietDiffersFromProfile = Boolean(profile && browseDiet !== profile.diet);
  const activeFilterCount =
    (cuisine ? 1 : 0) +
    (maxPriceRupees < 600 ? 1 : 0) +
    (maxEta ? 1 : 0) +
    (minRating ? 1 : 0) +
    (spiceLevel !== null ? 1 : 0) +
    (availabilityFilter !== "all" ? 1 : 0) +
    (dietDiffersFromProfile ? 1 : 0);

  const dishes = useMemo(() => {
    if (!data?.results) return [];
    const flattened: Array<{
      dish: DishOut;
      restaurantName: string;
      restaurantCity: string;
      eta: number | null;
      isOpen: boolean;
    }> = [];
    for (const item of data.results) {
      for (const dish of item.matching_dishes) {
        flattened.push({
          dish,
          restaurantName: item.restaurant.name,
          restaurantCity: item.restaurant.city,
          eta: item.restaurant.eta_minutes,
          isOpen: item.restaurant.is_open,
        });
      }
    }
    return flattened.slice(0, 24);
  }, [data]);

  const totalHidden = useMemo(
    () => (data?.results ?? []).reduce((sum, r) => sum + (r.hidden_for_safety || 0), 0),
    [data],
  );

  const handleAddDish = async (dish: DishOut, restaurantName: string, replaceCart = false) => {
    setAlert(null);
    try {
      await addToCart.mutateAsync({
        dish_id: dish.id,
        qty: 1,
        mode: "add",
        replace_cart: replaceCart,
      });
      setPendingReplace(null);
      setAddedDishId(dish.id);
      window.setTimeout(() => setAddedDishId((curr) => (curr === dish.id ? null : curr)), 1200);
    } catch (err) {
      if (isApiError(err)) {
        if (err.code === "CART_RESTAURANT_MISMATCH") {
          setPendingReplace({ dish, restaurantName });
          return;
        }
        setAlert({ code: err.code, message: err.message });
      } else {
        setAlert({ message: "Could not add dish to cart." });
      }
    }
  };

  const resetFilters = () => {
    setCuisine("");
    setMaxPriceRupees(600);
    setMaxEta(undefined);
    setMinRating(undefined);
    setSpiceLevel(null);
    setAvailabilityFilter("all");
    setBrowseDiet(profile?.diet ?? "veg");
  };

  if (profileIncomplete) {
    return (
      <div className="max-w-4xl mx-auto px-4 md:px-6 py-8 space-y-5">
        <div className="space-y-1">
          <h1 className="font-headline font-bold text-[30px] sm:text-[34px] leading-tight">
            Browse restaurants
          </h1>
          <p className="text-[13px] text-on-surface-variant flex items-center gap-1.5">
            <MapPin className="w-3.5 h-3.5 text-primary" />
            Delivering to: <span className="font-mono font-semibold text-on-surface">{profile?.address?.trim() || "None"}</span>
          </p>
        </div>
        <ProfileRequiredBanner missingFields={profile?.missing_profile_fields} />
      </div>
    );
  }

  return (
    <div className="max-w-6xl mx-auto px-4 md:px-6 py-6 space-y-6">
      {/* Header & Search */}
      <div className="space-y-4">
        <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-4">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="font-headline font-bold text-[30px] sm:text-[34px] leading-tight">
                Browse {city === "all" ? "all cities" : `in ${city}`}
              </h1>
              {profile && (
                <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-secondary-container text-on-secondary-container border border-secondary text-[11px] font-bold">
                  <ShieldCheck className="w-3.5 h-3.5" />
                  {DIET_LABEL[profile.diet]}
                  {profile.allergens.length > 0 &&
                    ` · No ${profile.allergens.map(formatAllergenName).join(", ")}`}
                </span>
              )}
            </div>
            <p className="text-[14px] text-on-surface-variant">
              Every restaurant and dish below is pre-filtered against your safety profile.
              {totalHidden > 0 && (
                <span className="ml-1.5 font-mono text-[12px] text-secondary font-medium">
                  ({totalHidden} unsafe dish{totalHidden === 1 ? "" : "es"} hidden)
                </span>
              )}
            </p>
            <p className="text-[12px] text-on-surface-variant flex items-center gap-1.5">
              <MapPin className="w-3.5 h-3.5 text-primary shrink-0" />
              <span>Delivering to:</span>
              <span className="font-semibold text-on-surface truncate max-w-md">
                {profile?.address?.trim() || "None"}
              </span>
            </p>
          </div>

          <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5">
            <label className="relative inline-flex items-center">
              <MapPin className="w-4 h-4 text-primary absolute left-3 pointer-events-none" />
              <select
                aria-label="Select city"
                value={city}
                onChange={(e) => setCity(e.target.value)}
                className="pl-9 pr-8 py-2 rounded-full bg-surface-lowest border-[1.5px] border-border-ink paper-card-sm text-[13px] font-semibold focus:outline-none cursor-pointer"
              >
                {SUPPORTED_CITIES.map((c) => (
                  <option key={c.name} value={c.name}>
                    {c.label}
                  </option>
                ))}
                <option value="all">All 6 cities</option>
              </select>
            </label>

            <label className="relative flex-1 sm:w-64">
              <Search className="w-4 h-4 text-on-surface-variant absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                type="search"
                value={queryText}
                onChange={(e) => setQueryText(e.target.value)}
                placeholder="Search restaurants or dishes..."
                className="w-full pl-9 pr-4 py-2 rounded-full bg-surface-lowest border-[1.5px] border-border-ink paper-card-sm text-[13px] focus:outline-none focus:ring-2 focus:ring-primary/40"
              />
            </label>
          </div>
        </div>

        {/* Filter toggle row */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setFiltersOpen((prev) => !prev)}
              aria-expanded={filtersOpen}
              className={cn(
                "inline-flex items-center gap-2 px-4 py-1.5 rounded-full border-[1.5px] paper-card-sm text-[13px] font-semibold cursor-pointer transition-colors",
                filtersOpen || activeFilterCount > 0
                  ? "bg-primary-container text-on-primary-container border-primary"
                  : "bg-surface-lowest text-on-surface border-border-ink hover:bg-surface-low",
              )}
            >
              <SlidersHorizontal className="w-3.5 h-3.5" />
              Filters
              {activeFilterCount > 0 ? (
                <span className="px-1.5 py-0.5 rounded-full bg-primary text-on-primary text-[10px] font-mono">
                  {activeFilterCount}
                </span>
              ) : (
                <span className="text-on-surface-variant font-normal">· All</span>
              )}
            </button>

            {dietDiffersFromProfile && profile && (
              <span className="px-3 py-1 rounded-full bg-tertiary-container text-on-tertiary-container border border-border-ink text-[12px] font-semibold">
                Filter: {DIET_LABEL[browseDiet]} · Profile default: {DIET_LABEL[profile.diet]}
              </span>
            )}
          </div>

          {activeFilterCount > 0 && (
            <button
              type="button"
              onClick={resetFilters}
              className="text-[12px] font-semibold text-primary hover:underline cursor-pointer"
            >
              Clear filters
            </button>
          )}
        </div>

        {/* Expanded Filter Panel */}
        {filtersOpen && (
          <div className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card p-5 space-y-5">
            <div className="grid sm:grid-cols-2 gap-5 pb-4 border-b border-outline-variant">
              <div className="space-y-2">
                <span className="text-[11px] font-bold uppercase tracking-wider text-on-surface-variant block">
                  Availability
                </span>
                <div className="flex flex-wrap gap-2">
                  {(
                    [
                      { id: "open", label: "Open Now" },
                      { id: "closed", label: "Closed Now" },
                    ] as const
                  ).map((opt) => {
                    const active = availabilityFilter === opt.id;
                    return (
                      <button
                        key={opt.id}
                        type="button"
                        onClick={() =>
                          setAvailabilityFilter((curr) => (curr === opt.id ? "all" : opt.id))
                        }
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
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-on-surface-variant">
                    Dietary Preference
                  </span>
                  <span className="text-[11px] text-on-surface-variant">
                    Browse filter only · never changes your Profile
                  </span>
                </div>
                <div className="flex flex-wrap gap-2">
                  {DIET_OPTIONS.map((opt) => {
                    const active = browseDiet === opt.id;
                    return (
                      <button
                        key={opt.id}
                        type="button"
                        onClick={() => setBrowseDiet(opt.id)}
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

            <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-5">
            <div className="space-y-2">
              <label htmlFor="filter-cuisine" className="text-[11px] font-bold uppercase tracking-wider text-on-surface-variant block">
                Cuisine
              </label>
              <select
                id="filter-cuisine"
                value={cuisine}
                onChange={(e) => setCuisine(e.target.value)}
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

            <div className="space-y-2">
              <span className="text-[11px] font-bold uppercase tracking-wider text-on-surface-variant block">
                Spice level (0–5)
              </span>
              <div className="grid grid-cols-4 gap-1.5">
                <button
                  type="button"
                  onClick={() => setSpiceLevel(null)}
                  className={cn(
                    "py-1.5 rounded-lg border text-[12px] font-semibold cursor-pointer",
                    spiceLevel === null
                      ? "bg-on-surface text-surface border-border-ink"
                      : "bg-surface-low border-outline-variant hover:border-border-ink",
                  )}
                >
                  Any
                </button>
                {SPICE_LEVELS.map((opt) => (
                  <button
                    key={opt.value}
                    type="button"
                    title={opt.label}
                    aria-label={`Spice level ${opt.label}`}
                    onClick={() => setSpiceLevel(opt.value)}
                    className={cn(
                      "py-1.5 rounded-lg border text-[12px] font-mono font-semibold cursor-pointer",
                      spiceLevel === opt.value
                        ? "bg-on-surface text-surface border-border-ink"
                        : "bg-surface-low border-outline-variant hover:border-border-ink",
                    )}
                  >
                    {opt.value}
                  </button>
                ))}
              </div>
              {spiceLevel !== null && (
                <p className="text-[11px] font-mono text-on-surface-variant">
                  Showing {SPICE_LEVELS[spiceLevel].label}
                </p>
              )}
            </div>

            <div className="space-y-2">
              <div className="flex justify-between text-[11px] font-bold uppercase tracking-wider text-on-surface-variant">
                <label htmlFor="filter-max-price">Max dish price</label>
                <span className="font-mono text-on-surface">
                  {maxPriceRupees >= 600 ? "Any" : `₹${maxPriceRupees}`}
                </span>
              </div>
              <input
                id="filter-max-price"
                type="range"
                min={100}
                max={600}
                step={25}
                value={maxPriceRupees}
                onChange={(e) => setMaxPriceRupees(Number(e.target.value))}
                className="w-full accent-primary cursor-pointer"
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-2">
                <label htmlFor="filter-max-eta" className="text-[11px] font-bold uppercase tracking-wider text-on-surface-variant block">
                  Max ETA
                </label>
                <select
                  id="filter-max-eta"
                  value={maxEta ?? ""}
                  onChange={(e) => setMaxEta(e.target.value ? Number(e.target.value) : undefined)}
                  className="w-full px-2.5 py-2 rounded-lg bg-surface-low border border-border-ink text-[12px]"
                >
                  <option value="">Any</option>
                  <option value="25">≤ 25 min</option>
                  <option value="30">≤ 30 min</option>
                  <option value="45">≤ 45 min</option>
                </select>
              </div>
              <div className="space-y-2">
                <label htmlFor="filter-min-rating" className="text-[11px] font-bold uppercase tracking-wider text-on-surface-variant block">
                  Min rating
                </label>
                <select
                  id="filter-min-rating"
                  value={minRating ?? ""}
                  onChange={(e) =>
                    setMinRating(e.target.value ? Number(e.target.value) : undefined)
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
        )}
      </div>

      {alert && (
        <GuardrailAlert
          code={alert.code}
          message={alert.message}
          onDismiss={() => setAlert(null)}
        />
      )}

      {error && (
        <GuardrailAlert
          code={isApiError(error) ? error.code : undefined}
          message={isApiError(error) ? error.message : "Failed to load restaurants."}
        />
      )}

      {/* Restaurants section */}
      <section className="space-y-3">
        <div className="flex items-center justify-between gap-2">
          <h2 className="font-headline font-semibold text-[22px] leading-7">
            Restaurants
            {data && (
              <span className="ml-2 font-sans text-[13px] font-medium text-on-surface-variant">
                {data.total} kitchen{data.total === 1 ? "" : "s"}
              </span>
            )}
          </h2>
        </div>

        {isLoading ? (
          <div className="grid md:grid-cols-3 gap-4">
            {Array.from({ length: 6 }).map((_, idx) => (
              <div
                key={idx}
                className="h-44 rounded-2xl bg-surface-lowest border border-outline-variant animate-pulse"
              />
            ))}
          </div>
        ) : (data?.results.length ?? 0) === 0 ? (
          <div className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink p-8 text-center space-y-2">
            <p className="font-headline text-[20px] font-semibold">No matching kitchens</p>
            <p className="text-[13px] text-on-surface-variant">
              Try clearing a filter or searching in another city.
            </p>
          </div>
        ) : (
          <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-4">
            {data!.results.map(({ restaurant, hidden_for_safety }) => {
              const outOfCity = !isSameCity(profile?.city, restaurant.city);
              return (
              <Link
                key={restaurant.id}
                href={`/restaurants/${restaurant.id}`}
                className="group rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card paper-card-press overflow-hidden flex flex-col"
              >
                <div className="p-4 flex items-start gap-3">
                  <div className="relative w-14 h-14 rounded-xl border border-border-ink overflow-hidden shrink-0">
                    <DishImage
                      src={restaurant.image_url}
                      alt={restaurant.name}
                      sizes="56px"
                    />
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-start justify-between gap-2">
                      <h3 className="font-headline font-semibold text-[18px] leading-6 truncate group-hover:text-primary transition-colors">
                        {restaurant.name}
                      </h3>
                      <span className="inline-flex items-center gap-0.5 px-2 py-0.5 rounded-full bg-tertiary-container text-on-tertiary-container border border-border-ink font-mono text-[11px] font-medium shrink-0">
                        {restaurant.rating.toFixed(1)}
                        <Star className="w-3 h-3 fill-current" />
                      </span>
                    </div>
                    <p className="text-[12px] text-on-surface-variant truncate">
                      {restaurant.cuisine} · {restaurant.city}
                    </p>
                    <div className="flex flex-wrap items-center gap-2 mt-2">
                      <span
                        className={cn(
                          "px-2 py-0.5 rounded-full text-[11px] font-bold border",
                          restaurant.is_open
                            ? "bg-secondary-container text-on-secondary-container border-secondary"
                            : "bg-error-container text-on-error-container border-error/50",
                        )}
                      >
                        {restaurant.is_open ? "Open now" : "Closed"}
                      </span>
                      {outOfCity && (
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-bold border bg-tertiary-container text-on-tertiary-container border-border-ink">
                          Browse only · Other city
                        </span>
                      )}
                      <span className="text-[11px] font-mono text-on-surface-variant">
                        {restaurant.open_hours}
                      </span>
                    </div>
                  </div>
                </div>

                <div className="mt-auto px-4 py-2.5 bg-surface-low border-t border-outline-variant flex items-center justify-between text-[12px]">
                  <span className="text-on-surface-variant font-mono">
                    {restaurant.eta_minutes ? `${restaurant.eta_minutes} min` : "—"}
                    {restaurant.distance_km !== null
                      ? ` · ${restaurant.distance_km.toFixed(1)} km`
                      : ""}
                    {" · "}
                    {"₹".repeat(Math.max(1, Math.min(4, restaurant.price_band)))}
                  </span>
                  <span className="font-semibold text-primary inline-flex items-center gap-1">
                    {hidden_for_safety > 0 && (
                      <span className="text-[10px] font-mono text-secondary mr-1">
                        {hidden_for_safety} hidden
                      </span>
                    )}
                    Menu
                    <ArrowRight className="w-3.5 h-3.5" />
                  </span>
                </div>
              </Link>
              );
            })}
          </div>
        )}
      </section>

      {/* Safe dishes grid */}
      {dishes.length > 0 && (
        <section className="space-y-3 pt-2">
          <div className="flex items-end justify-between gap-2">
            <div>
              <h2 className="font-headline font-semibold text-[22px] leading-7">
                Safe dishes for you
              </h2>
              <p className="text-[13px] text-on-surface-variant">
                Filtered by your {profile ? DIET_LABEL[profile.diet] : "veg"} lock and allergens.
              </p>
            </div>
            <span className="text-[12px] font-mono text-secondary font-medium">
              {dishes.length} shown
            </span>
          </div>

          <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {dishes.map(({ dish, restaurantName, restaurantCity, eta, isOpen }) => {
              const outOfCity = !isSameCity(profile?.city, restaurantCity);
              return (
              <article
                key={dish.id}
                className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card overflow-hidden flex flex-col"
              >
                <div className="relative aspect-[16/10] w-full border-b border-outline-variant">
                  <DishImage
                    src={dish.image_url}
                    alt={dish.name}
                    fallbackLabel={dish.base_name}
                  />
                  {eta !== null && (
                    <span className="absolute top-2.5 left-2.5 inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-surface-lowest/95 border border-border-ink font-mono text-[11px] font-medium">
                      <Clock className="w-3 h-3 text-primary" />
                      {eta} min
                    </span>
                  )}
                  {outOfCity && (
                    <span className="absolute top-2.5 right-2.5 px-2.5 py-0.5 rounded-full bg-tertiary-container/95 border border-border-ink text-[10px] font-bold text-on-tertiary-container">
                      Browse only · {restaurantCity}
                    </span>
                  )}
                </div>

                <div className="p-4 flex-1 flex flex-col gap-3">
                  <div className="space-y-1">
                    <div className="flex items-start gap-2">
                      <DietDot dietClass={dish.diet_class} className="mt-1" />
                      <div className="min-w-0">
                        <h3 className="font-semibold text-[15px] leading-5">{dish.name}</h3>
                        <p className="text-[12px] text-on-surface-variant truncate">
                          {restaurantName} · {restaurantCity}
                        </p>
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center justify-between gap-2">
                    <SpiceMeter level={dish.spice_level} />
                    <SafetyChip
                      label={dish.jain_friendly ? "Jain" : "Safe for you"}
                      variant={dish.jain_friendly ? "jain" : "safe"}
                    />
                  </div>

                  <div className="mt-auto pt-2 border-t border-surface-container flex items-center justify-between gap-2">
                    <span className="font-mono font-semibold text-[16px] tabular-nums">
                      {formatPaise(dish.price_paise)}
                    </span>
                    <button
                      type="button"
                      disabled={outOfCity || !isOpen || !dish.available || addToCart.isPending}
                      onClick={() => handleAddDish(dish, restaurantName)}
                      className={cn(
                        "inline-flex items-center gap-1 px-4 py-1.5 rounded-full border border-border-ink paper-card-sm text-[13px] font-semibold cursor-pointer transition-colors disabled:opacity-50 disabled:cursor-not-allowed",
                        addedDishId === dish.id
                          ? "bg-secondary text-on-secondary"
                          : "bg-primary text-on-primary hover:opacity-95",
                      )}
                    >
                      {!outOfCity && <Plus className="w-3.5 h-3.5" />}
                      {outOfCity
                        ? `Only in ${restaurantCity}`
                        : !isOpen
                          ? "Closed"
                          : addedDishId === dish.id
                            ? "Added"
                            : "Add"}
                    </button>
                  </div>
                </div>
              </article>
              );
            })}
          </div>
        </section>
      )}

      <ReplaceCartModal
        open={Boolean(pendingReplace)}
        currentRestaurant={cart?.restaurant_name}
        newRestaurant={pendingReplace?.restaurantName}
        dishName={pendingReplace?.dish.name}
        isSubmitting={addToCart.isPending}
        onCancel={() => setPendingReplace(null)}
        onConfirm={() => {
          if (pendingReplace) {
            void handleAddDish(pendingReplace.dish, pendingReplace.restaurantName, true);
          }
        }}
      />
    </div>
  );
}

export default function BrowsePage() {
  return (
    <AppShell>
      <RequireAuth title="Sign in to browse safe menus">
        <BrowseContent />
      </RequireAuth>
    </AppShell>
  );
}
