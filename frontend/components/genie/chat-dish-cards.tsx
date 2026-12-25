"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useIsMutating, useQuery } from "@tanstack/react-query";
import { Clock, Minus, Plus, Star } from "lucide-react";
import { useAddToCart, useCart, useRemoveFromCart } from "@/components/hooks/use-cart";
import { useAuth } from "@/components/providers/auth-provider";
import { DishImage } from "@/components/ui/dish-image";
import { GuardrailAlert } from "@/components/ui/guardrail-alert";
import { ReplaceCartModal } from "@/components/ui/replace-cart-modal";
import { DietDot, SafetyChip, SpiceMeter } from "@/components/ui/safety-badges";
import { api } from "@/lib/api";
import { isApiError } from "@/lib/errors";
import { formatRupees } from "@/lib/money";
import type { ChatDishCardItem, DietLiteral, DishLookupItem } from "@/lib/types";

function isDishCompatibleWithProfile(
  dish: ChatDishCardItem,
  diet: DietLiteral | undefined,
  blockedAllergens: string[],
): boolean {
  const blocked = new Set(blockedAllergens.map((a) => a.toLowerCase()));
  if (dish.allergens.some((a) => blocked.has(a.toLowerCase()))) {
    return false;
  }
  const dc = dish.diet_class.toLowerCase();
  if (diet === "any" || diet === "nonveg") {
    return true;
  }
  if (diet === "jain") {
    return dish.jain_friendly && (dc === "veg" || dc === "jain");
  }
  if (diet === "veg") {
    return dc === "veg" || dc === "jain";
  }
  if (diet === "eggetarian") {
    return dc === "veg" || dc === "jain" || dc === "egg" || dc === "eggetarian";
  }
  return true;
}

interface ChatDishCardsProps {
  dishes: ChatDishCardItem[];
  threadId?: string;
  cartOriginThreadId?: string | null;
  threadHasCartRestaurant?: boolean;
  onCartOriginChange?: (cartId: string, threadId: string) => void;
  onExplainDifferentRestaurant?: (dish: ChatDishCardItem, currentRestaurant: string) => void;
}

export function extractDishesFromToolResult(
  toolName: string,
  result: unknown,
): ChatDishCardItem[] {
  if (!result || typeof result !== "object") return [];
  const obj = result as Record<string, unknown>;
  if ("error" in obj) return [];

  const collected: ChatDishCardItem[] = [];

  if (toolName === "search_restaurants" && Array.isArray(obj.results)) {
    for (const item of obj.results) {
      if (!item || typeof item !== "object") continue;
      const entry = item as Record<string, unknown>;
      const rest =
        entry.restaurant && typeof entry.restaurant === "object"
          ? (entry.restaurant as Record<string, unknown>)
          : {};
      const restaurantName =
        typeof rest.name === "string" ? rest.name : undefined;
      const restaurantRating =
        typeof rest.rating === "number" ? rest.rating : null;
      const rawDishes = Array.isArray(entry.matching_dishes)
        ? entry.matching_dishes
        : [];
      for (const d of rawDishes) {
        const parsed = parseDish(d, restaurantName, restaurantRating);
        if (parsed) collected.push(parsed);
      }
    }
  } else if (toolName === "get_menu" && Array.isArray(obj.dishes)) {
    const rest =
      obj.restaurant && typeof obj.restaurant === "object"
        ? (obj.restaurant as Record<string, unknown>)
        : {};
    const restaurantName =
      typeof rest.name === "string" ? rest.name : undefined;
    const restaurantRating =
      typeof rest.rating === "number" ? rest.rating : null;
    for (const d of obj.dishes) {
      const parsed = parseDish(d, restaurantName, restaurantRating);
      if (parsed) collected.push(parsed);
    }
  }

  return collected.slice(0, 6);
}

function parseDish(
  raw: unknown,
  restaurantName?: string,
  restaurantRating?: number | null,
): ChatDishCardItem | null {
  if (!raw || typeof raw !== "object") return null;
  const d = raw as Record<string, unknown>;
  if (typeof d.id !== "string" || typeof d.name !== "string") return null;
  const priceInr =
    typeof d.price_inr === "number"
      ? d.price_inr
      : typeof d.price_paise === "number"
        ? d.price_paise / 100
        : 0;
  return {
    id: d.id,
    restaurant_id: typeof d.restaurant_id === "string" ? d.restaurant_id : "",
    restaurant_name: restaurantName,
    restaurant_rating: restaurantRating ?? null,
    name: d.name,
    diet_class: typeof d.diet_class === "string" ? d.diet_class : "veg",
    jain_friendly: Boolean(d.jain_friendly),
    spice_level: typeof d.spice_level === "number" ? d.spice_level : 0,
    allergens: Array.isArray(d.allergens)
      ? d.allergens.filter((a): a is string => typeof a === "string")
      : [],
    price_inr: priceInr,
    prep_minutes: typeof d.prep_minutes === "number" ? d.prep_minutes : 20,
    rating: typeof d.rating === "number" ? d.rating : 0,
    available: d.available !== false,
    image_url: typeof d.image_url === "string" ? d.image_url : null,
  };
}

export function ChatDishCards({
  dishes,
  threadId,
  cartOriginThreadId,
  threadHasCartRestaurant = false,
  onCartOriginChange,
  onExplainDifferentRestaurant,
}: ChatDishCardsProps) {
  const { profile, token } = useAuth();
  const { data: cart } = useCart();
  const addToCart = useAddToCart();
  const removeFromCart = useRemoveFromCart();
  const globalCartMutating = useIsMutating({ mutationKey: ["cart-mutate"] });

  const [alert, setAlert] = useState<{ code?: string; message: string } | null>(null);
  const [modalState, setModalState] = useState<{
    dish: ChatDishCardItem;
    mode: "replace" | "same-restaurant-choice";
  } | null>(null);
  const popupTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (popupTimerRef.current !== null) {
        window.clearTimeout(popupTimerRef.current);
      }
    };
  }, []);

  // Hydrate missing dish images/ratings from backend (restores old saved chat history after login).
  const idsNeedingHydration = useMemo(
    () =>
      dishes
        .filter((d) => !d.image_url || typeof d.restaurant_rating !== "number")
        .map((d) => d.id),
    [dishes],
  );

  const hydrationQuery = useQuery({
    queryKey: ["dish-lookup", idsNeedingHydration.join(",")],
    queryFn: () => api.lookupDishes(idsNeedingHydration),
    enabled: Boolean(token && idsNeedingHydration.length > 0),
    staleTime: 5 * 60 * 1000,
  });

  const hydratedById = useMemo(() => {
    const map = new Map<string, DishLookupItem>();
    for (const item of hydrationQuery.data ?? []) {
      map.set(item.id.toUpperCase(), item);
    }
    return map;
  }, [hydrationQuery.data]);

  const enrichedDishes = useMemo(
    () =>
      dishes.map((dish) => {
        const meta = hydratedById.get(dish.id.toUpperCase());
        if (!meta) return dish;
        return {
          ...dish,
          image_url: dish.image_url || meta.image_url,
          restaurant_id: dish.restaurant_id || meta.restaurant_id,
          restaurant_name: dish.restaurant_name || meta.restaurant_name,
          restaurant_rating:
            typeof dish.restaurant_rating === "number"
              ? dish.restaurant_rating
              : meta.restaurant_rating,
          rating: dish.rating > 0 ? dish.rating : meta.rating,
          available: meta.available,
        };
      }),
    [dishes, hydratedById],
  );

  if (enrichedDishes.length === 0) return null;

  const qtyByDish = new Map<string, number>();
  for (const line of cart?.items ?? []) {
    qtyByDish.set(line.dish_id, line.qty);
  }

  const busy = addToCart.isPending || removeFromCart.isPending || globalCartMutating > 0;

  const isNewChatForActiveCart = (): boolean => {
    if (!cart || cart.item_count === 0 || !cart.restaurant_id || !threadId) {
      return false;
    }
    const resolvedOrigin = cart.origin_thread_id ?? cartOriginThreadId ?? null;
    if (resolvedOrigin) {
      return resolvedOrigin !== threadId;
    }
    // Fallback when origin wasn't recorded yet: treat thread with prior activity for this
    // restaurant as the existing chat (Case 1 after logout/login).
    return !threadHasCartRestaurant;
  };

  const executeAdd = async (dish: ChatDishCardItem, replaceCart = false) => {
    setAlert(null);
    try {
      const updated = await addToCart.mutateAsync({
        dish_id: dish.id,
        qty: 1,
        mode: "add",
        replace_cart: replaceCart,
        ...(threadId ? { thread_id: threadId } : {}),
      });
      if (updated.cart_id && threadId && onCartOriginChange) {
        onCartOriginChange(updated.cart_id, threadId);
      }
      setModalState(null);
    } catch (err) {
      if (isApiError(err) && err.code === "CART_RESTAURANT_MISMATCH") {
        setModalState({ dish, mode: "replace" });
        return;
      }
      setModalState(null);
      setAlert(
        isApiError(err)
          ? { code: err.code, message: err.message }
          : { message: "Could not update cart." },
      );
    }
  };

  const handleAddClick = async (dish: ChatDishCardItem) => {
    setAlert(null);
    const hasCart = Boolean(cart && cart.item_count > 0 && cart.restaurant_id);
    if (!hasCart || !cart) {
      await executeAdd(dish, false);
      return;
    }

    const sameRestaurant =
      dish.restaurant_id.toUpperCase() === (cart.restaurant_id ?? "").toUpperCase();
    const isNewChat = isNewChatForActiveCart();

    if (sameRestaurant && !isNewChat) {
      // Case 1: Existing chat (including after logout/login), same restaurant -> add directly, no popup.
      await executeAdd(dish, false);
      return;
    }

    if (!sameRestaurant && !isNewChat) {
      // Case 2: Same existing chat, different restaurant -> Genie explains first, then popup appears.
      const currentRestName = cart.restaurant_name ?? "another restaurant";
      if (onExplainDifferentRestaurant) {
        onExplainDifferentRestaurant(dish, currentRestName);
        if (popupTimerRef.current !== null) {
          window.clearTimeout(popupTimerRef.current);
        }
        popupTimerRef.current = window.setTimeout(() => {
          setModalState({ dish, mode: "replace" });
        }, 350);
      } else {
        setModalState({ dish, mode: "replace" });
      }
      return;
    }

    if (!sameRestaurant && isNewChat) {
      // Case 3: New chat, different restaurant -> display replace-cart popup.
      setModalState({ dish, mode: "replace" });
      return;
    }

    // Case 4: New chat, same restaurant -> ask whether to add alongside or replace cart.
    setModalState({ dish, mode: "same-restaurant-choice" });
  };

  const handleDecrement = async (dish: ChatDishCardItem, currentQty: number) => {
    setAlert(null);
    try {
      if (currentQty <= 1) {
        await removeFromCart.mutateAsync(dish.id);
      } else {
        await addToCart.mutateAsync({
          dish_id: dish.id,
          qty: currentQty - 1,
          mode: "set",
        });
      }
    } catch (err) {
      setAlert(
        isApiError(err)
          ? { code: err.code, message: err.message }
          : { message: "Could not update quantity." },
      );
    }
  };

  return (
    <div className="space-y-2.5 pl-0 sm:pl-10">
      {alert && (
        <GuardrailAlert
          code={alert.code}
          message={alert.message}
          onDismiss={() => setAlert(null)}
        />
      )}

      <div className="grid sm:grid-cols-2 gap-2.5">
        {enrichedDishes.map((dish) => {
          const qty = qtyByDish.get(dish.id) ?? 0;
          return (
            <div
              key={dish.id}
              className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card-sm overflow-hidden flex flex-col justify-between"
            >
              <div className="relative aspect-[16/9] w-full border-b border-outline-variant bg-surface-low">
                <DishImage
                  src={dish.image_url}
                  alt={dish.name}
                  fallbackLabel={dish.name}
                  sizes="(max-width: 640px) 100vw, 320px"
                />
                <span className="absolute top-2 left-2 inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-surface-lowest/95 border border-border-ink font-mono text-[10px] font-medium">
                  <Clock className="w-2.5 h-2.5 text-primary" />
                  {dish.prep_minutes}m
                </span>
                <span className="absolute top-2 right-2 px-2 py-0.5 rounded-full bg-surface-lowest/95 border border-border-ink font-mono text-[12px] font-semibold tabular-nums">
                  {formatRupees(dish.price_inr)}
                </span>
              </div>

              <div className="p-3 space-y-2.5 flex-1 flex flex-col justify-between">
                <div className="space-y-1.5">
                  <div className="flex items-start gap-2 min-w-0">
                    <DietDot dietClass={dish.diet_class} size="sm" className="mt-0.5" />
                    <div className="min-w-0">
                      <p className="text-[14px] font-semibold leading-4 truncate">
                        {dish.name}
                      </p>
                      {dish.restaurant_name && (
                        <p className="text-[11px] font-medium text-on-surface-variant truncate mt-0.5">
                          {dish.restaurant_name}
                        </p>
                      )}
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
                    {typeof dish.restaurant_rating === "number" && (
                      <span
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-surface-low border border-outline-variant font-mono font-medium text-on-surface"
                        title="Restaurant rating"
                      >
                        Restaurant
                        <Star className="w-2.5 h-2.5 fill-tertiary text-tertiary" />
                        {dish.restaurant_rating.toFixed(1)}
                      </span>
                    )}
                    {dish.rating > 0 && (
                      <span
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-tertiary-container/80 border border-border-ink/40 font-mono font-medium text-on-tertiary-container"
                        title="Individual dish rating"
                      >
                        Dish
                        <Star className="w-2.5 h-2.5 fill-current" />
                        {dish.rating.toFixed(1)}
                      </span>
                    )}
                  </div>

                  <SpiceMeter level={dish.spice_level} />
                </div>

                <div className="flex items-center justify-between gap-2 pt-2 border-t border-surface-container">
                  <div className="flex items-center gap-1.5 min-w-0">
                    {!isDishCompatibleWithProfile(
                      dish,
                      profile?.diet,
                      profile?.allergens ?? [],
                    ) ? (
                      <SafetyChip label="Check profile" variant="warn" />
                    ) : dish.jain_friendly ? (
                      <SafetyChip label="Jain" variant="jain" />
                    ) : (
                      <SafetyChip label="Safe" variant="safe" />
                    )}
                  </div>

                  {qty === 0 ? (
                    <button
                      type="button"
                      disabled={busy || !dish.available}
                      onClick={() => void handleAddClick(dish)}
                      className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-primary text-on-primary border border-border-ink text-[12px] font-semibold hover:opacity-95 cursor-pointer disabled:opacity-50 shrink-0"
                    >
                      <Plus className="w-3.5 h-3.5" />
                      Add
                    </button>
                  ) : (
                    <div className="inline-flex items-center gap-1 rounded-full bg-surface-low border border-border-ink p-0.5 shrink-0">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleDecrement(dish, qty)}
                        aria-label={`Remove one ${dish.name}`}
                        className="w-6 h-6 rounded-full hover:bg-surface-container flex items-center justify-center cursor-pointer disabled:opacity-50"
                      >
                        <Minus className="w-3 h-3" />
                      </button>
                      <span className="min-w-[18px] text-center font-mono text-[12px] font-semibold tabular-nums">
                        {qty}
                      </span>
                      <button
                        type="button"
                        disabled={busy || !dish.available}
                        onClick={() => void handleAddClick(dish)}
                        aria-label={`Add one more ${dish.name}`}
                        className="w-6 h-6 rounded-full bg-primary text-on-primary flex items-center justify-center cursor-pointer disabled:opacity-50"
                      >
                        <Plus className="w-3 h-3" />
                      </button>
                    </div>
                  )}
                </div>
              </div>
            </div>
          );
        })}
      </div>

      <ReplaceCartModal
        open={Boolean(modalState)}
        mode={modalState?.mode}
        currentRestaurant={cart?.restaurant_name}
        newRestaurant={modalState?.dish.restaurant_name}
        dishName={modalState?.dish.name}
        isSubmitting={addToCart.isPending}
        onCancel={() => setModalState(null)}
        onConfirm={() => {
          if (modalState) void executeAdd(modalState.dish, true);
        }}
        onAddAlongside={() => {
          if (modalState) void executeAdd(modalState.dish, false);
        }}
      />
    </div>
  );
}
