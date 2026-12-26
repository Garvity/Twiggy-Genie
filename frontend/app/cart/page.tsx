"use client";

import { useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Banknote,
  Clock,
  MapPin,
  Minus,
  Plus,
  ShoppingBag,
  Trash2,
} from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { GroupOrderPanel } from "@/components/cart/group-order-panel";
import { OrderPreviewModal } from "@/components/orders/order-preview-modal";
import {
  useAddToCart,
  useCart,
  useClearCart,
  useRemoveFromCart,
} from "@/components/hooks/use-cart";
import { useAuth } from "@/components/providers/auth-provider";
import { DishImage } from "@/components/ui/dish-image";
import { GuardrailAlert } from "@/components/ui/guardrail-alert";
import { RequireAuth } from "@/components/ui/require-auth";
import { DietDot } from "@/components/ui/safety-badges";
import { formatAllergenName } from "@/lib/constants";
import { isApiError } from "@/lib/errors";
import { formatPaise } from "@/lib/money";

function CartContent() {
  const { profile } = useAuth();
  const { data: cart, isLoading } = useCart();
  const addToCart = useAddToCart();
  const removeFromCart = useRemoveFromCart();
  const clearCart = useClearCart();

  const [previewOpen, setPreviewOpen] = useState(false);
  const [alert, setAlert] = useState<{ code?: string; message: string } | null>(null);

  const handleQty = async (dishId: string, nextQty: number) => {
    setAlert(null);
    try {
      if (nextQty <= 0) {
        await removeFromCart.mutateAsync(dishId);
      } else {
        await addToCart.mutateAsync({ dish_id: dishId, qty: nextQty, mode: "set" });
      }
    } catch (err) {
      setAlert(
        isApiError(err)
          ? { code: err.code, message: err.message }
          : { message: "Could not update quantity." },
      );
    }
  };

  if (isLoading) {
    return (
      <div className="max-w-6xl mx-auto px-4 md:px-6 py-8">
        <div className="h-64 rounded-2xl bg-surface-lowest border border-outline-variant animate-pulse" />
      </div>
    );
  }

  return (
    <div className="max-w-6xl mx-auto px-3 sm:px-4 md:px-6 py-4 sm:py-6 pb-36 lg:pb-8 space-y-4 sm:space-y-6 overflow-x-clip">
      <div className="flex flex-wrap items-end justify-between gap-3 sm:gap-4">
        <div className="space-y-1 min-w-0">
          <Link
            href="/genie"
            className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-on-surface-variant hover:text-on-surface mb-1"
          >
            <ArrowLeft className="w-4 h-4" />
            Back to Genie
          </Link>
          <h1 className="font-headline font-bold text-[26px] sm:text-[32px] leading-8 sm:leading-9">
            Your Cart
          </h1>
          <p className="text-[13px] sm:text-[14px] text-on-surface-variant">
            Single-kitchen cart · {cart?.item_count ?? 0} item
            {(cart?.item_count ?? 0) === 1 ? "" : "s"}
          </p>
        </div>

        {cart && cart.item_count > 0 && (
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => clearCart.mutate()}
              disabled={clearCart.isPending}
              className="inline-flex items-center gap-1.5 px-3.5 sm:px-4 py-1.5 sm:py-2 rounded-full bg-surface-lowest border border-border-ink paper-card-sm text-[12px] sm:text-[13px] font-semibold hover:bg-error-container hover:text-on-error-container cursor-pointer disabled:opacity-50"
            >
              <Trash2 className="w-3.5 h-3.5" />
              Clear cart
            </button>
            {cart.restaurant_id && (
              <Link
                href={`/restaurants/${cart.restaurant_id}`}
                className="inline-flex items-center gap-1.5 px-3.5 sm:px-4 py-1.5 sm:py-2 rounded-full bg-surface-lowest border border-border-ink paper-card-sm text-[12px] sm:text-[13px] font-semibold hover:bg-surface-low"
              >
                <Plus className="w-3.5 h-3.5" />
                Add items
              </Link>
            )}
          </div>
        )}
      </div>

      {cart?.reset_reason === "STALE" && (
        <GuardrailAlert
          tone="warn"
          title="Cart expired"
          message="Your earlier cart had expired. You can start a fresh order anytime."
        />
      )}

      {alert && (
        <GuardrailAlert
          code={alert.code}
          message={alert.message}
          onDismiss={() => setAlert(null)}
        />
      )}

      {!cart || cart.items.length === 0 ? (
        <div className="rounded-3xl bg-surface-lowest border-2 border-border-ink paper-card p-12 text-center space-y-4">
          <div className="w-14 h-14 mx-auto rounded-2xl bg-surface-low border border-border-ink flex items-center justify-center">
            <ShoppingBag className="w-7 h-7 text-on-surface-variant" />
          </div>
          <div className="space-y-1">
            <h2 className="font-headline text-[24px] font-semibold">Your cart is empty</h2>
            <p className="text-[14px] text-on-surface-variant max-w-md mx-auto">
              Tell Genie what you&apos;re craving or browse safe menus filtered for your profile.
            </p>
          </div>
          <div className="flex flex-wrap justify-center gap-3 pt-2">
            <Link
              href="/genie"
              className="px-6 py-2.5 rounded-full bg-primary text-on-primary border-2 border-border-ink paper-card text-[14px] font-semibold"
            >
              Ask Genie
            </Link>
            <Link
              href="/browse"
              className="px-6 py-2.5 rounded-full bg-surface-lowest border border-border-ink paper-card-sm text-[14px] font-semibold hover:bg-surface-low"
            >
              Browse restaurants
            </Link>
          </div>
        </div>
      ) : (
        <div className="grid lg:grid-cols-12 gap-6 items-start">
          {/* Left kitchen & items column */}
          <div className="lg:col-span-8 min-w-0 space-y-4">
            <GroupOrderPanel hasCartItems={cart.items.length > 0} />

            <section className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card overflow-hidden">
              <div className="px-5 py-4 border-b border-outline-variant bg-surface-low flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap items-center gap-2.5">
                  <h2 className="font-headline font-semibold text-[22px] leading-7">
                    {cart.restaurant_name}
                  </h2>
                  <span className="px-2.5 py-0.5 rounded-full bg-secondary-container text-on-secondary-container border border-secondary text-[11px] font-bold">
                    {cart.restaurant_is_open === false ? "Closed" : "Open now"}
                  </span>
                  {cart.eta_minutes && (
                    <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-tertiary-container text-on-tertiary-container border border-border-ink font-mono text-[11px] font-medium">
                      <Clock className="w-3 h-3" />
                      {cart.eta_minutes} min ETA
                    </span>
                  )}
                </div>
                <span className="font-mono font-semibold text-[15px] tabular-nums">
                  {formatPaise(cart.subtotal_paise)}
                </span>
              </div>

              <div className="divide-y divide-surface-container">
                {cart.items.map((line) => (
                  <div
                    key={line.dish_id}
                    className="p-4 sm:p-5 flex flex-col sm:flex-row sm:items-center gap-3 sm:gap-4"
                  >
                    <div className="flex items-center gap-3 flex-1 min-w-0">
                      <div className="relative w-14 h-14 sm:w-16 sm:h-16 rounded-xl border border-border-ink overflow-hidden shrink-0">
                        <DishImage src={line.image_url} alt={line.name} sizes="64px" />
                      </div>

                      <div className="flex-1 min-w-0 space-y-1">
                        <div className="flex items-center gap-2 min-w-0">
                          <DietDot dietClass={line.diet_class} size="sm" />
                          <h3 className="font-semibold text-[15px] truncate">{line.name}</h3>
                          {line.jain_friendly && (
                            <span className="px-1.5 py-0.5 rounded bg-secondary-container text-on-secondary-container border border-secondary text-[10px] font-bold shrink-0">
                              Jain
                            </span>
                          )}
                        </div>
                        <p className="text-[12px] font-mono text-on-surface-variant break-words">
                          {formatPaise(line.unit_price_paise)} each · {line.prep_minutes}m prep
                          {line.allergens.length > 0 &&
                            ` · ${line.allergens.map(formatAllergenName).join(", ")}`}
                        </p>
                      </div>
                    </div>

                    <div className="flex items-center justify-between sm:justify-end gap-3 shrink-0">
                      <div className="inline-flex items-center gap-1 rounded-full bg-surface-low border border-border-ink p-0.5">
                        <button
                          type="button"
                          disabled={addToCart.isPending || removeFromCart.isPending}
                          onClick={() => handleQty(line.dish_id, line.qty - 1)}
                          aria-label={`Decrease quantity of ${line.name}`}
                          className="w-7 h-7 rounded-full hover:bg-surface-container flex items-center justify-center cursor-pointer disabled:opacity-50"
                        >
                          <Minus className="w-3.5 h-3.5" />
                        </button>
                        <span className="min-w-[20px] text-center font-mono text-[13px] font-semibold tabular-nums">
                          {line.qty}
                        </span>
                        <button
                          type="button"
                          disabled={addToCart.isPending || removeFromCart.isPending}
                          onClick={() => handleQty(line.dish_id, line.qty + 1)}
                          aria-label={`Increase quantity of ${line.name}`}
                          className="w-7 h-7 rounded-full bg-primary text-on-primary flex items-center justify-center cursor-pointer disabled:opacity-50"
                        >
                          <Plus className="w-3.5 h-3.5" />
                        </button>
                      </div>

                      <div className="flex items-center gap-2">
                        <span className="min-w-[56px] text-right font-mono font-semibold text-[14px] tabular-nums">
                          {formatPaise(line.line_total_paise)}
                        </span>

                        <button
                          type="button"
                          disabled={addToCart.isPending || removeFromCart.isPending}
                          onClick={() => removeFromCart.mutate(line.dish_id)}
                          aria-label={`Remove ${line.name}`}
                          className="p-1.5 text-on-surface-variant hover:text-error cursor-pointer disabled:opacity-50"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </section>

            {cart.warnings.length > 0 && (
              <GuardrailAlert
                tone="warn"
                title="Cart notices"
                message={cart.warnings.join(" • ")}
              />
            )}
          </div>

          {/* Right summary column */}
          <aside className="lg:col-span-4 min-w-0 space-y-3 sm:space-y-4 lg:sticky lg:top-[4.5rem]">
            <div className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card p-3.5 sm:p-4 flex items-start justify-between gap-3">
              <div className="flex items-start gap-2.5 min-w-0">
                <MapPin className="w-4 h-4 text-primary mt-0.5 shrink-0" />
                <div className="min-w-0">
                  <p className="text-[11px] font-bold uppercase tracking-wider text-on-surface-variant">
                    Delivering to
                  </p>
                  <p className="text-[14px] font-semibold truncate">
                    {profile?.address?.trim() || "None"}
                  </p>
                  {profile?.address?.trim() && profile?.city && (
                    <p className="text-[12px] text-on-surface-variant">{profile.city}</p>
                  )}
                </div>
              </div>
              <Link
                href="/profile"
                className="text-[12px] font-semibold text-primary hover:underline shrink-0"
              >
                Change
              </Link>
            </div>

            <div className="rounded-2xl bg-surface-lowest border-2 border-border-ink paper-card p-4 sm:p-5 [@media(max-height:700px)]:p-4 space-y-3 sm:space-y-4 [@media(max-height:700px)]:space-y-2.5">
              <h2 className="font-headline font-semibold text-[20px] sm:text-[22px] leading-7">
                Bill summary
              </h2>

              <div className="space-y-2 text-[14px] border-b border-outline-variant pb-3">
                <div className="flex justify-between">
                  <span className="text-on-surface-variant">
                    Item total ({cart.item_count})
                  </span>
                  <span className="font-mono tabular-nums">
                    {formatPaise(cart.subtotal_paise)}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-on-surface-variant">Delivery fee</span>
                  <span className="font-mono tabular-nums">
                    {cart.delivery_fee_paise > 0
                      ? formatPaise(cart.delivery_fee_paise)
                      : "Free"}
                  </span>
                </div>
                {cart.discount_paise > 0 && (
                  <div className="flex justify-between text-secondary">
                    <span>Discount</span>
                    <span className="font-mono tabular-nums">
                      -{formatPaise(cart.discount_paise)}
                    </span>
                  </div>
                )}
              </div>

              <div className="flex items-end justify-between">
                <span className="font-semibold text-[15px]">To pay</span>
                <span className="font-headline font-bold text-[28px] leading-8 tabular-nums">
                  {formatPaise(cart.total_paise)}
                </span>
              </div>

              <div className="flex items-center justify-between gap-2 rounded-xl bg-surface-low border border-outline-variant px-3 py-2 text-[12px]">
                <span className="inline-flex items-center gap-1.5 font-semibold">
                  <Banknote className="w-4 h-4 text-secondary" />
                  Cash on Delivery (COD)
                </span>
                <span className="font-mono text-on-surface-variant">Default</span>
              </div>

              {cart.requires_high_value_ack && (
                <div className="rounded-xl bg-tertiary-container text-on-tertiary-container border border-border-ink p-3 text-[12px] font-semibold flex items-start gap-2">
                  <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                  <span>
                    Orders over ₹2,000 require explicit confirmation in the preview modal.
                  </span>
                </div>
              )}

              <button
                type="button"
                onClick={() => setPreviewOpen(true)}
                disabled={cart.restaurant_is_open === false}
                className="w-full inline-flex items-center justify-center gap-2 py-3 rounded-full bg-primary text-on-primary border-2 border-border-ink paper-card paper-card-press text-[14px] font-semibold cursor-pointer disabled:opacity-50"
              >
                Preview &amp; confirm order
                <ArrowRight className="w-4 h-4" />
              </button>

              <p className="text-[11px] text-center text-on-surface-variant">
                You&apos;ll review everything before your order is placed.
              </p>
            </div>
          </aside>
        </div>
      )}

      <OrderPreviewModal open={previewOpen} onClose={() => setPreviewOpen(false)} />

      {/* Sticky mobile/tablet checkout bar (sits cleanly above mobile bottom nav) */}
      {cart && cart.items.length > 0 && (
        <div className="lg:hidden fixed bottom-16 inset-x-0 z-20 border-t-2 border-border-ink bg-surface/98 backdrop-blur-sm px-3 sm:px-4 py-2.5">
          <div className="max-w-6xl mx-auto flex items-center justify-between gap-3">
            <div className="min-w-0">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-on-surface-variant">
                {cart.item_count} item{cart.item_count === 1 ? "" : "s"} · To pay
              </p>
              <p className="font-headline font-bold text-[20px] leading-6 tabular-nums">
                {formatPaise(cart.total_paise)}
              </p>
            </div>
            <button
              type="button"
              onClick={() => setPreviewOpen(true)}
              disabled={cart.restaurant_is_open === false}
              className="inline-flex items-center justify-center gap-1.5 px-4 sm:px-5 py-2.5 rounded-full bg-primary text-on-primary border-2 border-border-ink paper-card-sm text-[13px] font-semibold cursor-pointer disabled:opacity-50 shrink-0"
            >
              Preview order
              <ArrowRight className="w-4 h-4" />
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

export default function CartPage() {
  return (
    <AppShell>
      <RequireAuth title="Sign in to view your cart">
        <CartContent />
      </RequireAuth>
    </AppShell>
  );
}
