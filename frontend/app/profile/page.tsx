"use client";

import { useState } from "react";
import Link from "next/link";
import {
  ArrowLeft,
  Check,
  Loader2,
  MapPin,
  ShieldAlert,
  UserRound,
} from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { ProfilePreviewCard } from "@/components/profile/profile-preview-card";
import { useAuth } from "@/components/providers/auth-provider";
import { GuardrailAlert } from "@/components/ui/guardrail-alert";
import { RequireAuth } from "@/components/ui/require-auth";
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

type ProfileTab = "profile" | "diet";

function ProfileForm({ initialProfile }: { initialProfile: ProfileOut }) {
  const { refreshProfile } = useAuth();
  const [tab, setTab] = useState<ProfileTab>("profile");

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
  const [savedBanner, setSavedBanner] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const clearSaved = () => setSavedBanner(null);

  const toggleAllergen = (id: string) => {
    clearSaved();
    setAllergens((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id],
    );
  };

  const handleSave = async () => {
    setError(null);
    setSavedBanner(null);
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
      setSavedBanner("Saved! Changes apply immediately across Genie, Browse, and /mcp.");
    } catch (err) {
      setError(isApiError(err) ? err.message : "Could not update profile.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="max-w-6xl mx-auto px-4 md:px-6 py-7 space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-1">
          <h1 className="font-headline font-bold text-[32px] leading-9">
            Your profile &amp; safety lock
          </h1>
          <p className="text-[14px] text-on-surface-variant">
            Update your delivery pin, dietary lock, blocked allergens, and default budget.
          </p>
        </div>

        <div
          role="tablist"
          aria-label="Profile sections"
          className="inline-flex p-1 rounded-full bg-surface-low border border-outline-variant"
        >
          <button
            type="button"
            role="tab"
            aria-selected={tab === "profile"}
            onClick={() => setTab("profile")}
            className={cn(
              "inline-flex items-center gap-1.5 px-4 py-1.5 rounded-full text-[13px] font-semibold cursor-pointer transition-colors",
              tab === "profile"
                ? "bg-primary text-on-primary border border-border-ink paper-card-sm"
                : "text-on-surface-variant hover:text-on-surface",
            )}
          >
            <UserRound className="w-3.5 h-3.5" />
            Profile &amp; Address
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === "diet"}
            onClick={() => setTab("diet")}
            className={cn(
              "inline-flex items-center gap-1.5 px-4 py-1.5 rounded-full text-[13px] font-semibold cursor-pointer transition-colors",
              tab === "diet"
                ? "bg-primary text-on-primary border border-border-ink paper-card-sm"
                : "text-on-surface-variant hover:text-on-surface",
            )}
          >
            <ShieldAlert className="w-3.5 h-3.5" />
            Diet &amp; Allergens
          </button>
        </div>
      </div>

      {savedBanner && (
        <div className="rounded-xl bg-secondary-container text-on-secondary-container border border-secondary px-4 py-3 text-[13px] font-semibold flex items-center gap-2">
          <Check className="w-4 h-4 shrink-0" />
          {savedBanner}
        </div>
      )}

      {error && (
        <GuardrailAlert
          tone="error"
          title="Save failed"
          message={error}
          onDismiss={() => setError(null)}
        />
      )}

      <div className="grid lg:grid-cols-12 gap-7 items-start">
        <fieldset disabled={saving} className="lg:col-span-8 space-y-5 min-w-0 disabled:opacity-75">
          {tab === "profile" ? (
            <>
              <section className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card p-6 space-y-4">
                <h2 className="font-semibold text-[16px]">Identity</h2>
                <div className="grid sm:grid-cols-2 gap-4">
                  <div className="space-y-1.5">
                    <label htmlFor="prof-name" className="text-[12px] font-bold uppercase tracking-wide text-on-surface-variant">
                      Full name
                    </label>
                    <input
                      id="prof-name"
                      type="text"
                      value={name}
                      onChange={(e) => {
                        clearSaved();
                        setName(e.target.value);
                      }}
                      className="w-full px-3.5 py-2.5 rounded-lg bg-surface-low border-[1.5px] border-border-ink text-[14px] focus:outline-none focus:ring-2 focus:ring-primary/40"
                    />
                  </div>
                  <div className="space-y-1.5">
                    <span className="text-[12px] font-bold uppercase tracking-wide text-on-surface-variant block">
                      Email
                    </span>
                    <div className="px-3.5 py-2.5 rounded-lg bg-surface-container border border-outline-variant text-[13px] text-on-surface-variant truncate">
                      {initialProfile.email || "Eval / sandbox user"}
                    </div>
                  </div>
                </div>
              </section>

              <section className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card p-6 space-y-4">
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <h2 className="font-semibold text-[16px]">Delivery address</h2>
                    <p className="text-[12px] text-on-surface-variant">
                      One active delivery address is stored on your profile and bound into order confirmation hashes.
                    </p>
                  </div>
                  <MapPin className="w-4 h-4 text-primary shrink-0" />
                </div>

                <div className="flex flex-wrap gap-2">
                  {SUPPORTED_CITIES.map((c) => {
                    const active = city === c.name;
                    return (
                      <button
                        key={c.name}
                        type="button"
                        onClick={() => {
                          clearSaved();
                          setCity(c.name);
                        }}
                        className={cn(
                          "px-3.5 py-1.5 rounded-full text-[13px] font-semibold border cursor-pointer",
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

                <label htmlFor="prof-address" className="sr-only">
                  Street address
                </label>
                <textarea
                  id="prof-address"
                  rows={2}
                  value={address}
                  onChange={(e) => {
                    clearSaved();
                    setAddress(e.target.value);
                  }}
                  placeholder={`Flat / Street / Landmark in ${city}`}
                  className="w-full px-3.5 py-2.5 rounded-lg bg-surface-low border-[1.5px] border-border-ink text-[14px] focus:outline-none focus:ring-2 focus:ring-primary/40"
                />
              </section>
            </>
          ) : (
            <>
              <section className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card p-6 space-y-4">
                <h2 className="font-semibold text-[16px]">Dietary preference</h2>
                <div className="grid sm:grid-cols-2 gap-3">
                  {DIET_OPTIONS.map((opt) => {
                    const active = diet === opt.id;
                    return (
                      <button
                        key={opt.id}
                        type="button"
                        onClick={() => {
                          clearSaved();
                          setDiet(opt.id);
                        }}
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
                <h2 className="font-semibold text-[16px]">Allergens to block</h2>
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
                      Carts above ₹2,000 always require an extra high-value acknowledgement.
                    </p>
                  </div>
                  <span className="font-mono font-semibold text-[18px] tabular-nums">
                    ₹{budgetRupees}
                  </span>
                </div>
                <input
                  id="prof-budget"
                  aria-label="Default meal budget in rupees"
                  type="range"
                  min={150}
                  max={2500}
                  step={50}
                  value={budgetRupees}
                  onChange={(e) => {
                    clearSaved();
                    setBudgetRupees(Number(e.target.value));
                  }}
                  className="w-full accent-primary cursor-pointer"
                />
              </section>
            </>
          )}

          <div className="flex items-center justify-between gap-3">
            <Link
              href="/genie"
              className="inline-flex items-center gap-1.5 px-5 py-2.5 rounded-full bg-surface-lowest border border-border-ink paper-card-sm text-[14px] font-semibold hover:bg-surface-low"
            >
              <ArrowLeft className="w-4 h-4" />
              Back to Genie
            </Link>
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
                  Save changes
                  <Check className="w-4 h-4" />
                </>
              )}
            </button>
          </div>
        </fieldset>

        <div className="lg:col-span-4">
          <ProfilePreviewCard
            name={name}
            email={initialProfile.email}
            city={city}
            address={address}
            diet={diet}
            allergens={allergens}
            budgetRupees={budgetRupees}
            badgeText={initialProfile.is_eval ? "SANDBOX USER" : "ACTIVE MEMBER"}
          />
        </div>
      </div>
    </div>
  );
}

function ProfileContent() {
  const { profile } = useAuth();
  if (!profile) return null;
  return <ProfileForm key={profile.id} initialProfile={profile} />;
}

export default function ProfilePage() {
  return (
    <AppShell>
      <RequireAuth title="Sign in to view your profile">
        <ProfileContent />
      </RequireAuth>
    </AppShell>
  );
}
