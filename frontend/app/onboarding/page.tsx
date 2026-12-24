"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  Loader2,
  MapPin,
  ShieldAlert,
  Utensils,
} from "lucide-react";
import { useAuth } from "@/components/providers/auth-provider";
import { ProfilePreviewCard } from "@/components/profile/profile-preview-card";
import { BrandMark } from "@/components/ui/brand-mark";
import { GuardrailAlert } from "@/components/ui/guardrail-alert";
import { RequireAuth } from "@/components/ui/require-auth";
import { ThemeToggle } from "@/components/ui/theme-toggle";
import { api } from "@/lib/api";
import {
  CANONICAL_ALLERGENS,
  CITY_BY_NAME,
  DIET_OPTIONS,
  SUPPORTED_CITIES,
} from "@/lib/constants";
import { isApiError } from "@/lib/errors";
import { paiseToRupeesInt, rupeesToPaise } from "@/lib/money";
import type { DietLiteral, ProfileOut } from "@/lib/types";
import { cn } from "@/lib/utils";

function OnboardingForm({ initialProfile }: { initialProfile: ProfileOut }) {
  const router = useRouter();
  const { refreshProfile } = useAuth();

  const [step, setStep] = useState<1 | 2>(1);
  const [name, setName] = useState(initialProfile.name || "");
  const [city, setCity] = useState(initialProfile.city || "Bengaluru");
  const [address, setAddress] = useState(initialProfile.address || "");
  const [diet, setDiet] = useState<DietLiteral>(initialProfile.diet || "veg");
  const [allergens, setAllergens] = useState<string[]>(initialProfile.allergens || []);
  const [budgetRupees, setBudgetRupees] = useState(
    initialProfile.default_budget_paise
      ? paiseToRupeesInt(initialProfile.default_budget_paise)
      : 500,
  );
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const toggleAllergen = (id: string) => {
    setAllergens((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id],
    );
  };

  const handleSave = async () => {
    setError(null);
    setSaving(true);
    try {
      const cityInfo = CITY_BY_NAME[city] ?? SUPPORTED_CITIES[0];
      await api.updateProfile({
        name: name.trim() || "Twiggy User",
        city,
        address: address.trim() || null,
        lat: cityInfo.lat,
        lng: cityInfo.lng,
        diet,
        allergens,
        default_budget_paise: rupeesToPaise(Math.max(0, Number(budgetRupees) || 0)),
      });
      await refreshProfile();
      router.push("/genie");
    } catch (err) {
      setError(isApiError(err) ? err.message : "Could not save your preferences.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="min-h-screen bg-surface text-on-surface flex flex-col">
      {/* Minimal onboarding header with stepper */}
      <header className="sticky top-0 z-20 border-b border-outline-variant bg-surface">
        <div className="max-w-6xl mx-auto px-5 py-3 flex items-center justify-between gap-4">
          <BrandMark href="/" />

          <div className="hidden sm:flex items-center gap-2 text-[12px] font-semibold">
            <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-secondary-container text-on-secondary-container border border-secondary">
              <Check className="w-3.5 h-3.5" />
              Account created
            </span>
            <span className="text-outline">→</span>
            <button
              type="button"
              onClick={() => setStep(1)}
              className={cn(
                "px-3 py-1 rounded-full border cursor-pointer",
                step === 1
                  ? "bg-primary-container text-on-primary-container border-primary"
                  : "bg-secondary-container text-on-secondary-container border-secondary",
              )}
            >
              1. Profile &amp; pin
            </button>
            <span className="text-outline">→</span>
            <button
              type="button"
              onClick={() => setStep(2)}
              className={cn(
                "px-3 py-1 rounded-full border cursor-pointer",
                step === 2
                  ? "bg-primary-container text-on-primary-container border-primary"
                  : "bg-surface-low text-on-surface-variant border-outline-variant",
              )}
            >
              2. Diet details
            </button>
          </div>

          <div className="flex items-center gap-3">
            <span className="text-[12px] font-mono text-on-surface-variant hidden md:inline">
              Step {step} of 2
            </span>
            <ThemeToggle />
          </div>
        </div>
        <div className="h-1 bg-surface-container">
          <div
            className="h-full bg-primary transition-all duration-200"
            style={{ width: step === 1 ? "50%" : "100%" }}
          />
        </div>
      </header>

      <main className="max-w-6xl w-full mx-auto px-5 py-8 grid lg:grid-cols-12 gap-8 items-start">
        <div className="lg:col-span-8 space-y-5">
          <div className="space-y-2">
            <span
              className={cn(
                "inline-flex px-2.5 py-0.5 rounded-full text-[11px] font-bold uppercase tracking-wider border",
                step === 1
                  ? "bg-tertiary-container text-on-tertiary-container border-border-ink"
                  : "bg-secondary-container text-on-secondary-container border-secondary",
              )}
            >
              {step === 1 ? "Welcome aboard" : "Step 2 · Diet & safety"}
            </span>
            <h1 className="font-headline font-bold text-[32px] leading-10">
              {step === 1 ? "Tell Genie who's at the table" : "Lock in your diet details"}
            </h1>
            <p className="text-[14px] text-on-surface-variant">
              {step === 1
                ? "Set your name, supported city, and delivery address so ETAs are calculated accurately."
                : "Your diet lock and blocked allergens are enforced in code before any dish enters your cart."}
            </p>
          </div>

          {error && (
            <GuardrailAlert
              tone="error"
              title="Could not save profile"
              message={error}
              onDismiss={() => setError(null)}
            />
          )}

          {step === 1 ? (
            <div className="space-y-5">
              <section className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card p-6 space-y-4">
                <div className="flex items-center justify-between">
                  <div>
                    <h2 className="font-semibold text-[16px]">Identity &amp; contact</h2>
                    <p className="text-[12px] text-on-surface-variant">
                      Used on your order confirmations and Genie greetings.
                    </p>
                  </div>
                  <Utensils className="w-4 h-4 text-primary" />
                </div>

                <div className="grid sm:grid-cols-2 gap-4">
                  <div className="space-y-1.5">
                    <label htmlFor="onb-name" className="text-[12px] font-bold uppercase tracking-wide text-on-surface-variant">
                      Full name
                    </label>
                    <input
                      id="onb-name"
                      type="text"
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      placeholder="Ananya Rao"
                      className="w-full px-3.5 py-2.5 rounded-lg bg-surface-low border-[1.5px] border-border-ink text-[14px] focus:outline-none focus:ring-2 focus:ring-primary/40"
                    />
                  </div>
                  <div className="space-y-1.5">
                    <span className="text-[12px] font-bold uppercase tracking-wide text-on-surface-variant block">
                      Signed-in email
                    </span>
                    <div className="px-3.5 py-2.5 rounded-lg bg-surface-container border border-outline-variant text-[13px] text-on-surface-variant truncate">
                      {initialProfile.email || "Account email"}
                    </div>
                  </div>
                </div>
              </section>

              <section className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card p-6 space-y-4">
                <div className="flex items-center justify-between">
                  <div>
                    <h2 className="font-semibold text-[16px]">Delivery address</h2>
                    <p className="text-[12px] text-on-surface-variant">
                      Twiggy stores one active delivery pin per profile across 6 Indian cities.
                    </p>
                  </div>
                  <MapPin className="w-4 h-4 text-primary" />
                </div>

                <div className="space-y-1.5">
                  <span className="text-[12px] font-bold uppercase tracking-wide text-on-surface-variant block">
                    City
                  </span>
                  <div className="flex flex-wrap gap-2">
                    {SUPPORTED_CITIES.map((c) => {
                      const active = city === c.name;
                      return (
                        <button
                          key={c.name}
                          type="button"
                          onClick={() => setCity(c.name)}
                          className={cn(
                            "px-3.5 py-1.5 rounded-full text-[13px] font-semibold border cursor-pointer transition-colors",
                            active
                              ? "bg-primary text-on-primary border-border-ink paper-card-sm"
                              : "bg-surface-low text-on-surface border-outline-variant hover:border-border-ink",
                          )}
                        >
                          {c.label}
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div className="space-y-1.5">
                  <label htmlFor="onb-address" className="text-[12px] font-bold uppercase tracking-wide text-on-surface-variant">
                    Street address
                  </label>
                  <textarea
                    id="onb-address"
                    rows={2}
                    value={address}
                    onChange={(e) => setAddress(e.target.value)}
                    placeholder={`Flat 4B, 12th Main, Indiranagar, ${city}`}
                    className="w-full px-3.5 py-2.5 rounded-lg bg-surface-low border-[1.5px] border-border-ink text-[14px] focus:outline-none focus:ring-2 focus:ring-primary/40"
                  />
                </div>
              </section>

              <div className="flex items-center justify-between gap-3 pt-1">
                <button
                  type="button"
                  onClick={() => router.push("/genie")}
                  className="px-5 py-2.5 rounded-full bg-surface-lowest border border-border-ink paper-card-sm text-[14px] font-semibold hover:bg-surface-low cursor-pointer"
                >
                  Skip for now
                </button>
                <button
                  type="button"
                  onClick={() => setStep(2)}
                  className="inline-flex items-center gap-2 px-6 py-3 rounded-full bg-primary text-on-primary border-2 border-border-ink paper-card paper-card-press text-[14px] font-semibold cursor-pointer"
                >
                  Save &amp; set diet details
                  <ArrowRight className="w-4 h-4" />
                </button>
              </div>
            </div>
          ) : (
            <div className="space-y-5">
              <section className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card p-6 space-y-4">
                <h2 className="font-semibold text-[16px]">Dietary preference</h2>
                <div className="grid sm:grid-cols-2 gap-3">
                  {DIET_OPTIONS.map((opt) => {
                    const active = diet === opt.id;
                    return (
                      <button
                        key={opt.id}
                        type="button"
                        onClick={() => setDiet(opt.id)}
                        className={cn(
                          "text-left p-4 rounded-xl border-[1.5px] transition-all cursor-pointer",
                          active
                            ? "bg-secondary-container text-on-secondary-container border-secondary paper-card-sm"
                            : "bg-surface-lowest border-outline-variant hover:border-border-ink",
                        )}
                      >
                        <p className="font-semibold text-[15px]">{opt.label}</p>
                        <p className="text-[12px] opacity-85 mt-1">{opt.description}</p>
                      </button>
                    );
                  })}
                </div>
              </section>

              <section className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card p-6 space-y-4">
                <div className="flex items-center justify-between">
                  <div>
                    <h2 className="font-semibold text-[16px]">Allergens to block</h2>
                    <p className="text-[12px] text-on-surface-variant">
                      All 7 canonical dataset allergens are rejected deterministically in code.
                    </p>
                  </div>
                  <ShieldAlert className="w-4 h-4 text-error" />
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                  {CANONICAL_ALLERGENS.map((item) => {
                    const active = allergens.includes(item.id);
                    return (
                      <button
                        key={item.id}
                        type="button"
                        onClick={() => toggleAllergen(item.id)}
                        className={cn(
                          "px-3 py-2.5 rounded-lg border text-left transition-all cursor-pointer",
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
                </div>
              </section>

              <section className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card p-6 space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <h2 className="font-semibold text-[16px]">Default meal budget</h2>
                    <p className="text-[12px] text-on-surface-variant">
                      Genie warns when a cart exceeds this amount. Stored as paise in Postgres.
                    </p>
                  </div>
                  <span className="font-mono font-semibold text-[18px] tabular-nums">
                    ₹{budgetRupees}
                  </span>
                </div>
                <input
                  id="onb-budget"
                  aria-label="Default meal budget in rupees"
                  type="range"
                  min={150}
                  max={2500}
                  step={50}
                  value={budgetRupees}
                  onChange={(e) => setBudgetRupees(Number(e.target.value))}
                  className="w-full accent-primary cursor-pointer"
                />
                <div className="flex justify-between text-[11px] font-mono text-on-surface-variant">
                  <span>₹150</span>
                  <span>₹1,000</span>
                  <span>₹2,500</span>
                </div>
              </section>

              <div className="flex items-center justify-between gap-3 pt-1">
                <button
                  type="button"
                  onClick={() => setStep(1)}
                  className="inline-flex items-center gap-1.5 px-5 py-2.5 rounded-full bg-surface-lowest border border-border-ink paper-card-sm text-[14px] font-semibold hover:bg-surface-low cursor-pointer"
                >
                  <ArrowLeft className="w-4 h-4" />
                  Back to profile
                </button>
                <button
                  type="button"
                  onClick={handleSave}
                  disabled={saving}
                  className="inline-flex items-center gap-2 px-6 py-3 rounded-full bg-primary text-on-primary border-2 border-border-ink paper-card paper-card-press text-[14px] font-semibold disabled:opacity-60 cursor-pointer"
                >
                  {saving ? (
                    <>
                      <Loader2 className="w-4 h-4 animate-spin" />
                      Saving...
                    </>
                  ) : (
                    <>
                      Save &amp; open Genie Chat
                      <ArrowRight className="w-4 h-4" />
                    </>
                  )}
                </button>
              </div>
            </div>
          )}
        </div>

        <div className="lg:col-span-4">
          <ProfilePreviewCard
            name={name}
            email={initialProfile.email}
            city={city}
            address={address}
            diet={diet}
            allergens={allergens}
            budgetRupees={budgetRupees}
          />
        </div>
      </main>
    </div>
  );
}

function OnboardingContent() {
  const { profile } = useAuth();
  if (!profile) return null;
  return <OnboardingForm key={profile.id} initialProfile={profile} />;
}

export default function OnboardingPage() {
  return (
    <RequireAuth>
      <OnboardingContent />
    </RequireAuth>
  );
}
