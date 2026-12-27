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
import {
  CHAT_DISH_IMAGE_LIMIT,
  deduplicateDishesById,
  extractAllDishesFromToolResult,
  sanitizeDishImageUrl,
} from "@/lib/chat-dishes";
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
  additionalDishes?: ChatDishCardItem[];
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
  return extractAllDishesFromToolResult(toolName, result).slice(0, CHAT_DISH_IMAGE_LIMIT);
}

export function ChatDishCards({
  dishes,
  additionalDishes = [],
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

  const uniqueFeatured = useMemo(() => deduplicateDishesById(dishes), [dishes]);

  const uniqueAdditional = useMemo(() => {
    const featuredIds = new Set(uniqueFeatured.map((d) => d.id.trim().toUpperCase()));
    return deduplicateDishesById(additionalDishes).filter(
      (d) => !featuredIds.has(d.id.trim().toUpperCase()),
    );
  }, [additionalDishes, uniqueFeatured]);

  // Hydrate missing dish images/ratings from backend (restores old saved chat history after login).
  const idsNeedingHydration = useMemo(
    () =>
      uniqueFeatured
        .filter((d) => !sanitizeDishImageUrl(d.image_url) || typeof d.restaurant_rating !== "number")
        .map((d) => d.id),
    [uniqueFeatured],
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
      uniqueFeatured.map((dish) => {
        const meta = hydratedById.get(dish.id.trim().toUpperCase());
        const existingUrl = sanitizeDishImageUrl(dish.image_url);
        if (!meta) return { ...dish, image_url: existingUrl };
        return {
          ...dish,
          image_url: existingUrl || sanitizeDishImageUrl(meta.image_url),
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
    [uniqueFeatured, hydratedById],
  );

  if (enrichedDishes.length === 0 && uniqueAdditional.length === 0) return null;

  const qtyByDish = new Map<string, number>();
  for (const line of cart?.items ?? []) {
    qtyByDish.set(line.dish_id.trim().toUpperCase(), line.qty);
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
          const qty = qtyByDish.get(dish.id.trim().toUpperCase()) ?? 0;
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

      {uniqueAdditional.length > 0 && (
        <section
          aria-label="More dishes matching your preferences"
          className="rounded-2xl bg-surface-low/70 border border-outline-variant p-3.5 space-y-2.5"
        >
          <div className="space-y-0.5">
            <div className="flex flex-wrap items-center gap-2">
              <h4 className="font-headline font-semibold text-[15px] leading-5 text-on-surface">
                More dishes matching your preferences
              </h4>
              <span className="px-2 py-0.5 rounded-full bg-surface-lowest border border-outline-variant font-mono text-[10px] font-semibold text-on-surface-variant tabular-nums">
                {uniqueAdditional.length}
              </span>
            </div>
            <p className="text-[12px] text-on-surface-variant">
              The following dishes also match your request and are listed as text (chat
              displays images for up to {CHAT_DISH_IMAGE_LIMIT} recommended dishes per
              reply):
            </p>
          </div>

          <ul className="divide-y divide-outline-variant/60 rounded-xl bg-surface-lowest border border-outline-variant overflow-hidden">
            {uniqueAdditional.map((dish) => {
              const qty = qtyByDish.get(dish.id.trim().toUpperCase()) ?? 0;
              const compatible = isDishCompatibleWithProfile(
                dish,
                profile?.diet,
                profile?.allergens ?? [],
              );
              return (
                <li
                  key={dish.id}
                  className="px-3 py-2.5 flex flex-col sm:flex-row sm:items-center justify-between gap-2"
                >
                  <div className="min-w-0 flex items-start gap-2">
                    <DietDot dietClass={dish.diet_class} size="sm" className="mt-1 shrink-0" />
                    <div className="min-w-0 space-y-0.5">
                      <p className="text-[13px] font-semibold leading-4 text-on-surface break-words">
                        {dish.name}
                        {dish.restaurant_name ? (
                          <span className="font-normal text-on-surface-variant">
                            {" "}
                            — {dish.restaurant_name}
                          </span>
                        ) : null}
                        <span className="font-mono font-semibold text-on-surface tabular-nums">
                          {" "}
                          — {formatRupees(dish.price_inr)}
                        </span>
                      </p>
                      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-on-surface-variant">
                        <span className="inline-flex items-center gap-0.5 font-mono tabular-nums">
                          <Clock className="w-2.5 h-2.5 text-primary" />
                          {dish.prep_minutes}m
                        </span>
                        {dish.rating > 0 && (
                          <span className="inline-flex items-center gap-0.5 font-mono tabular-nums">
                            <Star className="w-2.5 h-2.5 fill-tertiary text-tertiary" />
                            {dish.rating.toFixed(1)}
                          </span>
                        )}
                        {!compatible ? (
                          <SafetyChip label="Check profile" variant="warn" />
                        ) : dish.jain_friendly ? (
                          <SafetyChip label="Jain" variant="jain" />
                        ) : (
                          <SafetyChip label="Safe" variant="safe" />
                        )}
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center justify-end shrink-0">
                    {qty === 0 ? (
                      <button
                        type="button"
                        disabled={busy || !dish.available}
                        onClick={() => void handleAddClick(dish)}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-surface-lowest text-on-surface border border-border-ink text-[11px] font-semibold hover:bg-surface-low cursor-pointer disabled:opacity-50 shrink-0"
                      >
                        <Plus className="w-3 h-3" />
                        Add
                      </button>
                    ) : (
                      <div className="inline-flex items-center gap-1 rounded-full bg-surface-low border border-border-ink p-0.5 shrink-0">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleDecrement(dish, qty)}
                          aria-label={`Remove one ${dish.name}`}
                          className="w-5 h-5 rounded-full hover:bg-surface-container flex items-center justify-center cursor-pointer disabled:opacity-50"
                        >
                          <Minus className="w-3 h-3" />
                        </button>
                        <span className="min-w-[16px] text-center font-mono text-[11px] font-semibold tabular-nums">
                          {qty}
                        </span>
                        <button
                          type="button"
                          disabled={busy || !dish.available}
                          onClick={() => void handleAddClick(dish)}
                          aria-label={`Add one more ${dish.name}`}
                          className="w-5 h-5 rounded-full bg-primary text-on-primary flex items-center justify-center cursor-pointer disabled:opacity-50"
                        >
                          <Plus className="w-3 h-3" />
                        </button>
                      </div>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        </section>
      )}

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
