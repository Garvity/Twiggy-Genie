"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Briefcase,
  Home,
  Info,
  Loader2,
  MapPin,
  Pencil,
  Plus,
  Trash2,
} from "lucide-react";
import { AddressModal } from "@/components/profile/address-modal";
import { useAuth } from "@/components/providers/auth-provider";
import { api } from "@/lib/api";
import { isApiError } from "@/lib/errors";
import type { AddressCreate, AddressOut, ProfileOut } from "@/lib/types";
import { cn } from "@/lib/utils";

interface SavedAddressesSectionProps {
  defaultCity: string;
  onActiveAddressChanged?: (address: AddressOut | null) => void;
}

function LabelIcon({ label }: { label: string }) {
  if (label === "Work") return <Briefcase className="w-4 h-4" />;
  if (label === "Other") return <MapPin className="w-4 h-4" />;
  return <Home className="w-4 h-4" />;
}

export function SavedAddressesSection({
  defaultCity,
  onActiveAddressChanged,
}: SavedAddressesSectionProps) {
  const { refreshProfile, token } = useAuth();
  const queryClient = useQueryClient();

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<AddressOut | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const addressesQuery = useQuery({
    queryKey: ["addresses", token],
    queryFn: () => api.listAddresses(),
    enabled: Boolean(token),
  });

  const syncDefaultProfileCache = (active: AddressOut | null) => {
    queryClient.setQueryData<ProfileOut | undefined>(["profile", token], (prev) => {
      if (!prev) return prev;
      if (!active) {
        const missing = new Set(prev.missing_profile_fields ?? []);
        missing.add("address");
        return {
          ...prev,
          address: null,
          profile_complete: false,
          missing_profile_fields: [...missing],
        };
      }
      const nextMissing = (prev.missing_profile_fields ?? []).filter(
        (field) => field !== "address" && field !== "city",
      );
      return {
        ...prev,
        address: active.display_address,
        city: active.city,
        lat: active.lat ?? prev.lat,
        lng: active.lng ?? prev.lng,
        profile_complete: nextMissing.length === 0,
        missing_profile_fields: nextMissing,
      };
    });
    void queryClient.invalidateQueries({ queryKey: ["restaurants"] });
    void queryClient.invalidateQueries({ queryKey: ["menu"] });
    void queryClient.invalidateQueries({ queryKey: ["cart"] });
  };

  const saveMutation = useMutation({
    mutationFn: async (payload: AddressCreate) => {
      if (editing) {
        return api.updateAddress(editing.id, payload);
      }
      return api.createAddress(payload);
    },
    onSuccess: (saved) => {
      setActionError(null);
      setModalOpen(false);
      setEditing(null);
      queryClient.setQueryData<AddressOut[]>(["addresses", token], (prev) => {
        const current = prev ?? [];
        const exists = current.some((item) => item.id === saved.id);
        const updated = exists
          ? current.map((item) => (item.id === saved.id ? saved : item))
          : [...current, saved];
        return saved.is_default
          ? updated.map((item) => ({ ...item, is_default: item.id === saved.id }))
          : updated;
      });
      if (saved.is_default) {
        syncDefaultProfileCache(saved);
        onActiveAddressChanged?.(saved);
      }
    },
    onError: (err) => {
      setActionError(isApiError(err) ? err.message : "Could not save address.");
    },
  });

  const selectMutation = useMutation({
    mutationFn: (id: string) => api.selectAddress(id),
    onSuccess: (selected) => {
      setActionError(null);
      queryClient.setQueryData<AddressOut[]>(["addresses", token], (prev) =>
        (prev ?? []).map((item) => ({
          ...item,
          is_default: item.id === selected.id,
        })),
      );
      syncDefaultProfileCache(selected);
      onActiveAddressChanged?.(selected);
    },
    onError: (err) => {
      setActionError(isApiError(err) ? err.message : "Could not switch address.");
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api.deleteAddress(id),
    onSuccess: async (_data, deletedId) => {
      setActionError(null);
      const prev = queryClient.getQueryData<AddressOut[]>(["addresses", token]) ?? [];
      const deletedItem = prev.find((item) => item.id === deletedId);
      const remaining = prev.filter((item) => item.id !== deletedId);

      queryClient.setQueryData<AddressOut[]>(["addresses", token], remaining);

      if (deletedItem?.is_default) {
        if (remaining.length > 0) {
          // Single refetch only when backend promoted a replacement default address.
          try {
            const refreshed = await api.listAddresses();
            queryClient.setQueryData(["addresses", token], refreshed);
            const nextActive = refreshed.find((a) => a.is_default) ?? refreshed[0] ?? null;
            syncDefaultProfileCache(nextActive);
            onActiveAddressChanged?.(nextActive);
          } catch {
            void refreshProfile();
          }
        } else {
          syncDefaultProfileCache(null);
          onActiveAddressChanged?.(null);
        }
      }
    },
    onError: (err) => {
      setActionError(isApiError(err) ? err.message : "Could not delete address.");
    },
  });

  const addresses = addressesQuery.data ?? [];
  const busy =
    saveMutation.isPending || selectMutation.isPending || deleteMutation.isPending;

  return (
    <section className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card p-6 space-y-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="font-semibold text-[16px]">Delivery address</h2>
          <p className="text-[12px] text-on-surface-variant">
            Genie filters kitchens and delivery times around your selected pin.
          </p>
        </div>
        <MapPin className="w-4 h-4 text-primary shrink-0 mt-1" />
      </div>

      <div className="rounded-xl bg-surface-low border border-outline-variant px-3.5 py-2.5 flex items-start gap-2.5 text-[12px] text-on-surface-variant">
        <Info className="w-4 h-4 shrink-0 mt-0.5 text-on-surface" />
        <p>
          Twiggy currently supports services in{" "}
          <strong className="text-on-surface">
            Bengaluru, Mumbai, Delhi, Hyderabad, Pune, and Chennai
          </strong>
          . New cities will be added in the future.
        </p>
      </div>

      <div className="flex items-center justify-between gap-2 pt-1">
        <h3 className="text-[13px] font-semibold text-on-surface">Saved addresses</h3>
        <button
          type="button"
          disabled={busy}
          onClick={() => {
            setActionError(null);
            setEditing(null);
            setModalOpen(true);
          }}
          className="inline-flex items-center gap-1 px-3.5 py-1.5 rounded-full bg-surface-lowest border border-border-ink paper-card-sm text-[12px] font-semibold hover:bg-surface-low cursor-pointer disabled:opacity-50"
        >
          <Plus className="w-3.5 h-3.5" />
          Add address
        </button>
      </div>

      {actionError && !modalOpen && (
        <p className="text-[12px] font-semibold text-error bg-error-container border border-error rounded-lg px-3 py-2">
          {actionError}
        </p>
      )}

      {addressesQuery.isLoading ? (
        <div className="py-6 flex items-center justify-center gap-2 text-[13px] text-on-surface-variant">
          <Loader2 className="w-4 h-4 animate-spin text-primary" />
          Loading saved addresses...
        </div>
      ) : addressesQuery.isError && addressesQuery.data === undefined ? (
        <div className="rounded-xl bg-error-container/70 border border-error p-4 text-center space-y-2">
          <p className="text-[13px] font-semibold text-on-error-container">
            Could not load your saved addresses.
          </p>
          <button
            type="button"
            onClick={() => void addressesQuery.refetch()}
            className="px-4 py-1.5 rounded-full bg-surface-lowest border border-border-ink text-[12px] font-semibold cursor-pointer hover:bg-surface-low"
          >
            Try again
          </button>
        </div>
      ) : addresses.length === 0 ? (
        <div className="rounded-xl border border-dashed border-outline-variant p-5 text-center space-y-1.5">
          <p className="text-[13px] font-medium text-on-surface-variant">
            No saved addresses yet. Add your Home or Work address to get accurate ETAs.
          </p>
        </div>
      ) : (
        <div className="space-y-2.5">
          {addresses.map((addr) => {
            const active = addr.is_default;
            const subtitle = [
              [addr.flat_no, addr.building].filter(Boolean).join(", "),
              [addr.city, addr.pincode].filter(Boolean).join(" "),
              addr.phone,
            ]
              .filter(Boolean)
              .join(" · ");

            return (
              <div
                key={addr.id}
                className={cn(
                  "rounded-xl border p-3.5 flex items-center justify-between gap-3 transition-colors",
                  active
                    ? "bg-surface-low border-[1.5px] border-border-ink paper-card-sm"
                    : "bg-surface-lowest border-outline-variant hover:border-border-ink",
                )}
              >
                <button
                  type="button"
                  disabled={busy || active}
                  onClick={() => selectMutation.mutate(addr.id)}
                  className="flex items-center gap-3 min-w-0 flex-1 text-left cursor-pointer disabled:cursor-default"
                >
                  <span
                    className={cn(
                      "w-9 h-9 rounded-lg border flex items-center justify-center shrink-0",
                      active
                        ? "bg-surface-lowest border-border-ink text-on-surface"
                        : "bg-surface-low border-outline-variant text-on-surface-variant",
                    )}
                  >
                    <LabelIcon label={addr.label} />
                  </span>
                  <div className="min-w-0">
                    <p className="text-[14px] font-semibold truncate">
                      {addr.label} · {addr.area}
                    </p>
                    <p className="text-[12px] text-on-surface-variant truncate">
                      {subtitle}
                    </p>
                  </div>
                </button>

                <div className="flex items-center gap-1.5 shrink-0">
                  {active && (
                    <span className="px-2.5 py-0.5 rounded-full bg-secondary-container text-on-secondary-container border border-secondary text-[11px] font-bold">
                      Selected
                    </span>
                  )}
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      setActionError(null);
                      setEditing(addr);
                      setModalOpen(true);
                    }}
                    aria-label={`Edit ${addr.label} address`}
                    title="Edit address"
                    className="w-8 h-8 rounded-full border border-outline-variant bg-surface-lowest hover:border-border-ink hover:bg-surface-low flex items-center justify-center cursor-pointer disabled:opacity-50"
                  >
                    <Pencil className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => deleteMutation.mutate(addr.id)}
                    aria-label={`Delete ${addr.label} address`}
                    title="Delete address"
                    className="w-8 h-8 rounded-full border border-outline-variant bg-surface-lowest hover:border-error hover:bg-error-container hover:text-error flex items-center justify-center cursor-pointer disabled:opacity-50"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      <AddressModal
        open={modalOpen}
        editingAddress={editing}
        defaultCity={defaultCity}
        submitting={saveMutation.isPending}
        error={actionError}
        onCancel={() => {
          setModalOpen(false);
          setEditing(null);
          setActionError(null);
        }}
        onSave={(payload) => {
          saveMutation.mutate(payload);
        }}
      />
    </section>
  );
}
