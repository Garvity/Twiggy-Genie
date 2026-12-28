"use client";

import { Suspense, useMemo, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowLeft,
  Clock,
  Minus,
  Plus,
  ShieldCheck,
  SlidersHorizontal,
  Star,
} from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import {
  filterRestaurantDishes,
  MenuFilterPanel,
} from "@/components/filters/menu-filter-panel";
import { useAddToCart, useCart, useRemoveFromCart } from "@/components/hooks/use-cart";
import { useAuth } from "@/components/providers/auth-provider";
import { DishImage } from "@/components/ui/dish-image";
import { GuardrailAlert } from "@/components/ui/guardrail-alert";
import { ReplaceCartModal } from "@/components/ui/replace-cart-modal";
import { RequireAuth } from "@/components/ui/require-auth";
import { DietDot, SafetyChip, SpiceMeter } from "@/components/ui/safety-badges";
import { api } from "@/lib/api";
import { DIET_LABEL, formatAllergenName, isSameCity } from "@/lib/constants";
import { formatDistanceLabel } from "@/lib/distance";
import { isApiError } from "@/lib/errors";
import { formatPaise } from "@/lib/money";
import type { DietLiteral, DishOut } from "@/lib/types";
import { cn } from "@/lib/utils";

/** Dishes revealed before the user expands a large menu. */
const MENU_DISH_PAGE_SIZE = 24;

function RestaurantMenuContent() {
  const params = useParams<{ id: string }>();
  const restaurantId = params?.id ?? "";
  const { profile } = useAuth();
  const { data: cart } = useCart();
  const addToCart = useAddToCart();
  const removeFromCart = useRemoveFromCart();

  const [filtersOpen, setFiltersOpen] = useState(false);
  const [availabilityFilter, setAvailabilityFilter] = useState<
    "all" | "available" | "unavailable"
  >("available");
  const [spiceLevel, setSpiceLevel] = useState<number | null>(null);
  const [menuDiet, setMenuDiet] = useState<DietLiteral>(profile?.diet ?? "veg");
  const [maxPriceRupees, setMaxPriceRupees] = useState<number>(600);
  const [maxEta, setMaxEta] = useState<number | undefined>(undefined);
  const [minRating, setMinRating] = useState<number | undefined>(undefined);
  const [alert, setAlert] = useState<{ code?: string; message: string } | null>(null);
  const [pendingReplace, setPendingReplace] = useState<DishOut | null>(null);

  const includeUnavailable = availabilityFilter !== "available";

  const safetyKey = profile
    ? `${profile.id}:${profile.diet}:${[...profile.allergens].sort().join(",")}`
    : "";

  const { data, isLoading, isFetching, error } = useQuery({
    queryKey: ["menu", restaurantId, includeUnavailable, safetyKey],
    queryFn: () => api.getRestaurantMenu(restaurantId, includeUnavailable),
    enabled: Boolean(restaurantId && profile),
    placeholderData: (prev, prevQuery) =>
      prevQuery?.queryKey[1] === restaurantId &&
      prevQuery?.queryKey[3] === safetyKey
        ? prev
        : undefined,
  });

  const filteredDishes = useMemo(() => {
    if (!data) return [];
    return filterRestaurantDishes(data.dishes, data.restaurant.eta_minutes, {
      availability: availabilityFilter,
      diet: menuDiet,
      spiceLevel,
      maxPriceRupees,
      maxEta,
      minRating,
    });
  }, [data, availabilityFilter, menuDiet, spiceLevel, maxPriceRupees, maxEta, minRating]);

  // A new filter combination restarts progressive menu disclosure.
  const filterSignature = `${restaurantId}|${availabilityFilter}|${menuDiet}|${spiceLevel}|${maxPriceRupees}|${maxEta}|${minRating}`;
  const [dishExpansion, setDishExpansion] = useState({
    key: filterSignature,
    count: MENU_DISH_PAGE_SIZE,
  });
  const visibleDishCount =
    dishExpansion.key === filterSignature ? dishExpansion.count : MENU_DISH_PAGE_SIZE;
  const setVisibleDishCount = (count: number) =>
    setDishExpansion({ key: filterSignature, count });

  const visibleDishes = useMemo(
    () => filteredDishes.slice(0, visibleDishCount),
    [filteredDishes, visibleDishCount],
  );
  const totalSafeDishes = data?.total_dishes ?? data?.dishes.length ?? 0;

  const dietDiffersFromProfile = Boolean(profile && menuDiet !== profile.diet);
  const activeFilterCount =
    (availabilityFilter !== "available" ? 1 : 0) +
    (dietDiffersFromProfile ? 1 : 0) +
    (spiceLevel !== null ? 1 : 0) +
    (maxPriceRupees < 600 ? 1 : 0) +
    (maxEta ? 1 : 0) +
    (minRating ? 1 : 0);

  const resetFilters = () => {
    setAvailabilityFilter("available");
    setMenuDiet(profile?.diet ?? "veg");
    setSpiceLevel(null);
    setMaxPriceRupees(600);
    setMaxEta(undefined);
    setMinRating(undefined);
  };

  const cartQtyByDish = useMemo(() => {
    const map = new Map<string, number>();
    if (cart && cart.restaurant_id === restaurantId) {
      for (const line of cart.items) {
        map.set(line.dish_id, line.qty);
      }
    }
    return map;
  }, [cart, restaurantId]);

  const handleQty = async (
    dish: DishOut,
    qty: number,
    mode: "add" | "set" = "add",
    replaceCart = false,
  ) => {
    setAlert(null);
    try {
      if (mode === "set" && qty <= 0) {
        await removeFromCart.mutateAsync(dish.id);
        return;
      }
      await addToCart.mutateAsync({
        dish_id: dish.id,
        qty,
        mode,
        replace_cart: replaceCart,
      });
      setPendingReplace(null);
    } catch (err) {
      if (isApiError(err)) {
        if (err.code === "CART_RESTAURANT_MISMATCH") {
          setPendingReplace(dish);
          return;
        }
        setAlert({ code: err.code, message: err.message });
      } else {
        setAlert({ message: "Could not update cart." });
      }
    }
  };

  if (isLoading) {
    return (
      <div className="max-w-6xl mx-auto px-4 md:px-6 py-8 space-y-6">
        <div className="h-32 rounded-2xl bg-surface-lowest border border-outline-variant animate-pulse" />
        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {Array.from({ length: 6 }).map((_, idx) => (
            <div
              key={idx}
              className="h-64 rounded-2xl bg-surface-lowest border border-outline-variant animate-pulse"
            />
          ))}
        </div>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="max-w-3xl mx-auto px-4 py-12 space-y-4">
        <Link
          href="/browse"
          className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-on-surface-variant hover:text-on-surface"
        >
          <ArrowLeft className="w-4 h-4" />
          Back to Browse
        </Link>
        <GuardrailAlert
          code={isApiError(error) ? error.code : "NOT_FOUND"}
          message={
            isApiError(error)
              ? error.message
              : "Could not load this restaurant menu."
          }
        />
      </div>
    );
  }

  const { restaurant, dishes, hidden_for_safety } = data;
  const outOfCity = !isSameCity(profile?.city, restaurant.city);

  return (
    <div className="max-w-6xl mx-auto px-4 md:px-6 py-6 space-y-6">
      <Link
        href="/browse"
        className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-on-surface-variant hover:text-on-surface"
      >
        <ArrowLeft className="w-4 h-4" />
        Back to Browse
      </Link>

      {/* Restaurant Header */}
      <section className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card p-5 sm:p-6 flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div className="flex items-start gap-4">
          <div className="relative w-16 h-16 sm:w-20 sm:h-20 rounded-xl border border-border-ink overflow-hidden shrink-0">
            <DishImage src={restaurant.image_url} alt={restaurant.name} sizes="80px" preload />
          </div>
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="font-headline font-bold text-[26px] sm:text-[32px] leading-tight">
                {restaurant.name}
              </h1>
              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-tertiary-container text-on-tertiary-container border border-border-ink font-mono text-[12px] font-medium">
                {restaurant.rating.toFixed(1)}
                <Star className="w-3.5 h-3.5 fill-current" />
              </span>
              <span
                className={cn(
                  "px-2.5 py-0.5 rounded-full text-[11px] font-bold border",
                  restaurant.is_open
                    ? "bg-secondary-container text-on-secondary-container border-secondary"
                    : "bg-error-container text-on-error-container border-error/50",
                )}
              >
                {restaurant.is_open ? "Open now" : "Closed"}
              </span>
            </div>
            <p className="text-[13px] text-on-surface-variant">
              {restaurant.cuisine} · {restaurant.city} · Hours {restaurant.open_hours}
            </p>
            <p className="text-[12px] font-mono text-on-surface-variant">
              {restaurant.eta_minutes ? `ETA ${restaurant.eta_minutes} min` : "ETA unavailable"}
              {formatDistanceLabel(restaurant).text
                ? ` · ${formatDistanceLabel(restaurant).text}`
                : ""}
              {" · "}
              {"₹".repeat(Math.max(1, Math.min(4, restaurant.price_band)))}
            </p>
          </div>
        </div>

        <div className="flex flex-col items-start md:items-end gap-1.5 shrink-0">
          {profile && (
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-secondary-container text-on-secondary-container border border-secondary text-[12px] font-bold">
              <ShieldCheck className="w-3.5 h-3.5" />
              Profile: {DIET_LABEL[profile.diet]}
              {profile.allergens.length > 0 &&
                ` · No ${profile.allergens.map(formatAllergenName).join(", ")}`}
            </span>
          )}
          <span className="text-[12px] font-mono text-on-surface-variant">
            Showing {visibleDishes.length} of {filteredDishes.length} matching dish
            {filteredDishes.length === 1 ? "" : "es"}
            {totalSafeDishes > filteredDishes.length &&
              ` · ${totalSafeDishes} safe on the menu`}
            {hidden_for_safety > 0 && ` · ${hidden_for_safety} hidden for safety`}
          </span>
        </div>
      </section>

      {outOfCity && (
        <GuardrailAlert
          tone="warn"
          code="RESTAURANT_OUT_OF_CITY"
          title="Browse only — different city"
          message={`${restaurant.name} is in ${restaurant.city}, which is outside your saved address city (${profile?.city || "None"}). You can browse its menu, but ordering is only available from restaurants in ${profile?.city || "your city"}.`}
        />
      )}

      {!restaurant.is_open && (
        <GuardrailAlert
          tone="warn"
          code="RESTAURANT_CLOSED"
          title="Kitchen is currently closed"
          message={`Ordering is disabled while ${restaurant.name} is closed (hours: ${restaurant.open_hours}). The backend blocks add-to-cart deterministically.`}
        />
      )}

      {alert && (
        <GuardrailAlert
          code={alert.code}
          message={alert.message}
          onDismiss={() => setAlert(null)}
        />
      )}

      <div className="space-y-3">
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
                <span className="text-on-surface-variant font-normal">· Available</span>
              )}
            </button>

            {dietDiffersFromProfile && profile && (
              <span className="px-3 py-1 rounded-full bg-tertiary-container text-on-tertiary-container border border-border-ink text-[12px] font-semibold">
                Filter: {DIET_LABEL[menuDiet]} · Profile default: {DIET_LABEL[profile.diet]}
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-3">
            {activeFilterCount > 0 && (
              <button
                type="button"
                onClick={resetFilters}
                className="text-[12px] font-semibold text-primary hover:underline cursor-pointer"
              >
                Clear filters
              </button>
            )}
            {hidden_for_safety > 0 && (
              <span className="text-[12px] font-semibold text-secondary">
                {hidden_for_safety} dish{hidden_for_safety === 1 ? "" : "es"} filtered out by your diet/allergen lock
              </span>
            )}
          </div>
        </div>

        {filtersOpen && (
          <MenuFilterPanel
            idPrefix="menu-filter"
            availabilityOptions={[
              { id: "available", label: "Available" },
              { id: "unavailable", label: "Currently unavailable" },
            ]}
            availability={availabilityFilter}
            onAvailabilityChange={(next) =>
              setAvailabilityFilter(next as "all" | "available" | "unavailable")
            }
            diet={menuDiet}
            onDietChange={setMenuDiet}
            dietNote="Temporary menu filter only · never changes your Profile"
            spiceLevel={spiceLevel}
            onSpiceLevelChange={setSpiceLevel}
            maxPriceRupees={maxPriceRupees}
            onMaxPriceChange={setMaxPriceRupees}
            maxEta={maxEta}
            onMaxEtaChange={setMaxEta}
            minRating={minRating}
            onMinRatingChange={setMinRating}
          />
        )}
      </div>

      {/* Dish cards */}
      {filteredDishes.length === 0 ? (
        <div className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink p-8 text-center space-y-2">
          <p className="font-headline text-[20px] font-semibold">
            {dishes.length === 0
              ? "No dishes match this availability"
              : "No dishes match your filters"}
          </p>
          <p className="text-[13px] text-on-surface-variant">
            Try clearing a temporary filter to see more dishes from {restaurant.name}.
          </p>
          {activeFilterCount > 0 && (
            <button
              type="button"
              onClick={resetFilters}
              className="mt-1 px-4 py-1.5 rounded-full bg-surface-low border border-border-ink text-[12px] font-semibold hover:bg-surface-container cursor-pointer"
            >
              Clear filters
            </button>
          )}
        </div>
      ) : (
      <div
        className={cn(
          "grid sm:grid-cols-2 lg:grid-cols-3 gap-4 transition-opacity",
          isFetching && "opacity-60",
        )}
      >
        {visibleDishes.map((dish) => {
          const qty = cartQtyByDish.get(dish.id) ?? 0;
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
                <span className="absolute top-2.5 left-2.5 inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-surface-lowest/95 border border-border-ink font-mono text-[11px] font-medium">
                  <Clock className="w-3 h-3 text-primary" />
                  {dish.prep_minutes} min prep
                </span>
                {!dish.available && (
                  <span className="absolute top-2.5 right-2.5 px-2.5 py-0.5 rounded-full bg-error-container text-on-error-container border border-error text-[11px] font-bold">
                    Unavailable
                  </span>
                )}
              </div>

              <div className="p-4 flex-1 flex flex-col gap-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-start gap-2 min-w-0">
                    <DietDot dietClass={dish.diet_class} className="mt-1" />
                    <div className="min-w-0">
                      <h2 className="font-semibold text-[15px] leading-5">{dish.name}</h2>
                      <p className="font-mono text-[11px] text-on-surface-variant mt-0.5">
                        {dish.id} · ★ {dish.rating.toFixed(1)}
                      </p>
                    </div>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-1.5">
                  <SafetyChip
                    label={dish.jain_friendly ? "Jain" : "Safe for you"}
                    variant={dish.jain_friendly ? "jain" : "safe"}
                  />
                  {dish.allergens.map((allergen) => (
                    <span
                      key={allergen}
                      className="px-2 py-0.5 rounded-full bg-surface-low border border-outline-variant text-[10px] font-semibold uppercase"
                    >
                      {formatAllergenName(allergen)}
                    </span>
                  ))}
                </div>

                <SpiceMeter level={dish.spice_level} />

                <div className="mt-auto pt-2.5 border-t border-surface-container flex items-center justify-between gap-2">
                  <span className="font-mono font-semibold text-[16px] tabular-nums">
                    {formatPaise(dish.price_paise)}
                  </span>

                  {qty > 0 ? (
                    <div className="inline-flex items-center gap-1 rounded-full bg-surface-low border border-border-ink p-0.5">
                      <button
                        type="button"
                        aria-label={`Decrease quantity of ${dish.name}`}
                        disabled={addToCart.isPending || removeFromCart.isPending}
                        onClick={() => handleQty(dish, qty - 1, "set")}
                        className="w-7 h-7 rounded-full hover:bg-surface-container flex items-center justify-center cursor-pointer"
                      >
                        <Minus className="w-3.5 h-3.5" />
                      </button>
                      <span className="min-w-[20px] text-center font-mono text-[13px] font-semibold tabular-nums">
                        {qty}
                      </span>
                      <button
                        type="button"
                        aria-label={`Increase quantity of ${dish.name}`}
                        disabled={outOfCity || !restaurant.is_open || !dish.available || addToCart.isPending}
                        onClick={() => handleQty(dish, qty + 1, "set")}
                        className="w-7 h-7 rounded-full bg-primary text-on-primary flex items-center justify-center cursor-pointer disabled:opacity-50"
                      >
                        <Plus className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  ) : (
                    <button
                      type="button"
                      disabled={outOfCity || !restaurant.is_open || !dish.available || addToCart.isPending}
                      onClick={() => handleQty(dish, 1, "add")}
                      className="inline-flex items-center gap-1 px-4 py-1.5 rounded-full bg-primary text-on-primary border border-border-ink paper-card-sm text-[13px] font-semibold hover:opacity-95 disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
                    >
                      {!outOfCity && <Plus className="w-3.5 h-3.5" />}
                      {outOfCity ? "Other city" : "Add"}
                    </button>
                  )}
                </div>
              </div>
            </article>
          );
        })}
      </div>
      )}

      {(filteredDishes.length > visibleDishes.length ||
        visibleDishCount > MENU_DISH_PAGE_SIZE) && (
        <div className="flex flex-wrap items-center justify-center gap-2">
          {filteredDishes.length > visibleDishes.length && (
            <>
              <button
                type="button"
                onClick={() =>
                  setVisibleDishCount(
                    Math.min(filteredDishes.length, visibleDishCount + MENU_DISH_PAGE_SIZE),
                  )
                }
                className="inline-flex items-center gap-2 px-5 py-2 rounded-full bg-surface-lowest border-[1.5px] border-border-ink paper-card-sm text-[13px] font-semibold hover:bg-surface-low cursor-pointer"
              >
                Show more dishes ({filteredDishes.length - visibleDishes.length} more)
              </button>
              <button
                type="button"
                onClick={() => setVisibleDishCount(filteredDishes.length)}
                className="px-4 py-2 rounded-full bg-surface-lowest border border-outline-variant text-[12px] font-medium hover:border-border-ink cursor-pointer"
              >
                Show all ({filteredDishes.length})
              </button>
            </>
          )}
          {visibleDishCount > MENU_DISH_PAGE_SIZE && (
            <button
              type="button"
              onClick={() => setVisibleDishCount(MENU_DISH_PAGE_SIZE)}
              className="px-4 py-2 rounded-full bg-surface-low border border-border-ink text-[12px] font-semibold hover:bg-surface-container cursor-pointer"
            >
              Show less
            </button>
          )}
        </div>
      )}

      {isFetching && !isLoading && (
        <p className="text-[12px] font-mono text-on-surface-variant text-center" aria-live="polite">
          Refreshing menu...
        </p>
      )}

      {/* Floating cart bar when user has items */}
      {cart && cart.item_count > 0 && (
        <div className="fixed bottom-20 md:bottom-6 inset-x-4 z-20 flex justify-center pointer-events-none">
          <Link
            href="/cart"
            className="pointer-events-auto inline-flex items-center gap-4 px-5 py-3 rounded-full bg-primary text-on-primary border-2 border-border-ink paper-card paper-card-press text-[14px] font-semibold"
          >
            <span>
              {cart.item_count} item{cart.item_count === 1 ? "" : "s"} ·{" "}
              {formatPaise(cart.total_paise)}
            </span>
            <span className="font-mono text-[12px] opacity-90 truncate max-w-[160px]">
              {cart.restaurant_name}
            </span>
            <span>View cart →</span>
          </Link>
        </div>
      )}

      <ReplaceCartModal
        open={Boolean(pendingReplace)}
        currentRestaurant={cart?.restaurant_name}
        newRestaurant={restaurant.name}
        dishName={pendingReplace?.name}
        isSubmitting={addToCart.isPending}
        onCancel={() => setPendingReplace(null)}
        onConfirm={() => {
          if (pendingReplace) {
            void handleQty(pendingReplace, 1, "add", true);
          }
        }}
      />
    </div>
  );
}

export default function RestaurantMenuPage() {
  return (
    <AppShell>
      <RequireAuth title="Sign in to view menus">
        <Suspense
          fallback={
            <div className="max-w-6xl mx-auto px-4 py-12">
              <div className="h-40 rounded-2xl bg-surface-lowest border border-outline-variant animate-pulse" />
            </div>
          }
        >
          <RestaurantMenuContent />
        </Suspense>
      </RequireAuth>
    </AppShell>
  );
}
