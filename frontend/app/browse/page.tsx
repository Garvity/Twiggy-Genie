"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { useInfiniteQuery } from "@tanstack/react-query";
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
import { MenuFilterPanel } from "@/components/filters/menu-filter-panel";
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
  DIET_LABEL,
  formatAllergenName,
  isSameCity,
  SUPPORTED_CITIES,
} from "@/lib/constants";
import { isApiError } from "@/lib/errors";
import { formatDistanceLabel } from "@/lib/distance";
import { formatPaise, rupeesToPaise } from "@/lib/money";
import type { DietLiteral, DishOut, RestaurantSearchResult } from "@/lib/types";
import { cn } from "@/lib/utils";

/** Restaurants requested per page. */
const BROWSE_PAGE_SIZE = 36;
/** Dishes revealed before the user expands the grid. */
const BROWSE_DISH_PAGE_SIZE = 24;

function BrowseContent() {
  const { profile } = useAuth();
  const { data: cart } = useCart();
  const addToCart = useAddToCart();

  const profileIncomplete = Boolean(
    profile && profile.profile_complete === false,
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
      limit: BROWSE_PAGE_SIZE,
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

  const {
    data,
    isLoading,
    error,
    fetchNextPage,
    hasNextPage,
    isFetchingNextPage,
  } = useInfiniteQuery({
    queryKey: ["restaurants", safetyKey, searchParams],
    queryFn: ({ pageParam }) =>
      api.searchRestaurants({ ...searchParams, offset: pageParam as number }),
    initialPageParam: 0,
    getNextPageParam: (lastPage) =>
      lastPage.has_more && typeof lastPage.next_offset === "number"
        ? lastPage.next_offset
        : undefined,
    enabled: Boolean(profile) && !profileIncomplete,
  });

  // Filters/sort/diet changes start a fresh result set, so restart dish expansion too.
  const filterSignature = useMemo(
    () => JSON.stringify(searchParams),
    [searchParams],
  );
  const [dishExpansion, setDishExpansion] = useState({
    key: filterSignature,
    count: BROWSE_DISH_PAGE_SIZE,
  });
  const visibleDishCount =
    dishExpansion.key === filterSignature ? dishExpansion.count : BROWSE_DISH_PAGE_SIZE;
  const setVisibleDishCount = (count: number) =>
    setDishExpansion({ key: filterSignature, count });

  const pages = useMemo(() => data?.pages ?? [], [data]);
  const totalRestaurants = pages[0]?.total ?? 0;

  const dietDiffersFromProfile = Boolean(profile && browseDiet !== profile.diet);
  const activeFilterCount =
    (cuisine ? 1 : 0) +
    (maxPriceRupees < 600 ? 1 : 0) +
    (maxEta ? 1 : 0) +
    (minRating ? 1 : 0) +
    (spiceLevel !== null ? 1 : 0) +
    (availabilityFilter !== "all" ? 1 : 0) +
    (dietDiffersFromProfile ? 1 : 0);

  /** Restaurants accumulated across loaded pages, de-duplicated by restaurant id. */
  const restaurantItems = useMemo(() => {
    const seen = new Set<string>();
    const out: RestaurantSearchResult[] = [];
    for (const page of pages) {
      for (const item of page.results) {
        if (seen.has(item.restaurant.id)) continue;
        seen.add(item.restaurant.id);
        out.push(item);
      }
    }
    return out;
  }, [pages]);

  const allDishes = useMemo(() => {
    const seen = new Set<string>();
    const flattened: Array<{
      dish: DishOut;
      restaurantName: string;
      restaurantCity: string;
      eta: number | null;
      isOpen: boolean;
    }> = [];
    for (const item of restaurantItems) {
      for (const dish of item.matching_dishes) {
        if (seen.has(dish.id)) continue;
        seen.add(dish.id);
        flattened.push({
          dish,
          restaurantName: item.restaurant.name,
          restaurantCity: item.restaurant.city,
          eta: item.restaurant.eta_minutes,
          isOpen: item.restaurant.is_open,
        });
      }
    }
    return flattened;
  }, [restaurantItems]);

  const dishes = useMemo(
    () => allDishes.slice(0, visibleDishCount),
    [allDishes, visibleDishCount],
  );

  const totalHidden = useMemo(
    () => restaurantItems.reduce((sum, r) => sum + (r.hidden_for_safety || 0), 0),
    [restaurantItems],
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
          <MenuFilterPanel
            idPrefix="filter"
            availabilityOptions={[
              { id: "open", label: "Open Now" },
              { id: "closed", label: "Closed Now" },
            ]}
            availability={availabilityFilter}
            onAvailabilityChange={(next) =>
              setAvailabilityFilter(next as "all" | "open" | "closed")
            }
            diet={browseDiet}
            onDietChange={setBrowseDiet}
            dietNote="Browse filter only · never changes your Profile"
            showCuisine
            cuisine={cuisine}
            onCuisineChange={setCuisine}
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
            {pages.length > 0 && (
              <span className="ml-2 font-sans text-[13px] font-medium text-on-surface-variant">
                Showing {restaurantItems.length} of {totalRestaurants} kitchen
                {totalRestaurants === 1 ? "" : "s"}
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
        ) : restaurantItems.length === 0 ? (
          <div className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink p-8 text-center space-y-2">
            <p className="font-headline text-[20px] font-semibold">No matching kitchens</p>
            <p className="text-[13px] text-on-surface-variant">
              Try clearing a filter or searching in another city.
            </p>
          </div>
        ) : (
          <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-4">
            {restaurantItems.map(({ restaurant, hidden_for_safety }) => {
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
                    {formatDistanceLabel(restaurant).text
                      ? ` · ${formatDistanceLabel(restaurant).text}`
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

        {hasNextPage && (
          <div className="flex justify-center pt-1">
            <button
              type="button"
              onClick={() => void fetchNextPage()}
              disabled={isFetchingNextPage}
              className="inline-flex items-center gap-2 px-5 py-2 rounded-full bg-surface-lowest border-[1.5px] border-border-ink paper-card-sm text-[13px] font-semibold hover:bg-surface-low cursor-pointer disabled:opacity-50"
            >
              {isFetchingNextPage
                ? "Loading more kitchens..."
                : `Load more restaurants (${Math.max(0, totalRestaurants - restaurantItems.length)} left)`}
            </button>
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
              Showing {dishes.length} of {allDishes.length} loaded dish
              {allDishes.length === 1 ? "" : "es"}
              {hasNextPage ? " · load more kitchens for more" : ""}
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

          {(dishes.length < allDishes.length ||
            visibleDishCount > BROWSE_DISH_PAGE_SIZE) && (
            <div className="flex flex-wrap justify-center gap-2 pt-1">
              {dishes.length < allDishes.length && (
                <button
                  type="button"
                  onClick={() =>
                    setVisibleDishCount(
                      Math.min(allDishes.length, visibleDishCount + BROWSE_DISH_PAGE_SIZE),
                    )
                  }
                  className="inline-flex items-center gap-2 px-5 py-2 rounded-full bg-surface-lowest border-[1.5px] border-border-ink paper-card-sm text-[13px] font-semibold hover:bg-surface-low cursor-pointer"
                >
                  Show more dishes ({allDishes.length - dishes.length} more)
                </button>
              )}
              {visibleDishCount > BROWSE_DISH_PAGE_SIZE && (
                <button
                  type="button"
                  onClick={() => setVisibleDishCount(BROWSE_DISH_PAGE_SIZE)}
                  className="px-4 py-2 rounded-full bg-surface-low border border-border-ink text-[12px] font-semibold hover:bg-surface-container cursor-pointer"
                >
                  Show less
                </button>
              )}
            </div>
          )}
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
