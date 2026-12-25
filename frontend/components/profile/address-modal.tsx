"use client";

import { useState } from "react";
import { Briefcase, Check, Home, Loader2, MapPin, X } from "lucide-react";
import { useDialogFocus } from "@/components/hooks/use-dialog-focus";
import { CITY_BY_NAME, SUPPORTED_CITIES } from "@/lib/constants";
import type { AddressCreate, AddressLabel, AddressOut } from "@/lib/types";
import { cn } from "@/lib/utils";

interface AddressModalProps {
  open: boolean;
  editingAddress: AddressOut | null;
  defaultCity?: string;
  submitting?: boolean;
  error?: string | null;
  onCancel: () => void;
  onSave: (payload: AddressCreate) => void;
}

const ADDRESS_LABELS: Array<{ id: AddressLabel; icon: typeof Home }> = [
  { id: "Home", icon: Home },
  { id: "Work", icon: Briefcase },
  { id: "Other", icon: MapPin },
];

function AddressModalBody({
  editingAddress,
  defaultCity,
  submitting,
  error,
  onCancel,
  onSave,
}: Omit<AddressModalProps, "open">) {
  const initialLabel: AddressLabel =
    editingAddress?.label === "Work" || editingAddress?.label === "Other"
      ? editingAddress.label
      : "Home";

  const [label, setLabel] = useState<AddressLabel>(initialLabel);
  const [flatNo, setFlatNo] = useState(editingAddress?.flat_no ?? "");
  const [building, setBuilding] = useState(editingAddress?.building ?? "");
  const [street, setStreet] = useState(editingAddress?.street ?? "");
  const [area, setArea] = useState(editingAddress?.area ?? "");
  const [landmark, setLandmark] = useState(editingAddress?.landmark ?? "");
  const [pincode, setPincode] = useState(editingAddress?.pincode ?? "");
  const [city, setCity] = useState(
    editingAddress?.city || defaultCity || SUPPORTED_CITIES[0].name,
  );
  const [phone, setPhone] = useState(editingAddress?.phone ?? "");
  const [validationError, setValidationError] = useState<string | null>(null);
  const dialogRef = useDialogFocus<HTMLFormElement>(onCancel, submitting);

  const isEditing = Boolean(editingAddress);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!flatNo.trim()) {
      setValidationError("Please enter a flat or house number.");
      return;
    }
    if (!area.trim()) {
      setValidationError("Please enter your area or locality.");
      return;
    }
    if (phone.trim().length < 5) {
      setValidationError("Please enter a valid contact phone number.");
      return;
    }
    setValidationError(null);
    const cityInfo = CITY_BY_NAME[city] ?? SUPPORTED_CITIES[0];
    const shouldSendCityCoords = !editingAddress || editingAddress.city !== cityInfo.name;
    onSave({
      label,
      flat_no: flatNo.trim(),
      building: building.trim(),
      street: street.trim(),
      area: area.trim(),
      landmark: landmark.trim(),
      pincode: pincode.trim(),
      city: cityInfo.name,
      phone: phone.trim(),
      ...(shouldSendCityCoords ? { lat: cityInfo.lat, lng: cityInfo.lng } : {}),
    });
  };

  const displayError = validationError ?? error;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55 backdrop-blur-[2px] overflow-y-auto"
      role="dialog"
      aria-modal="true"
      aria-labelledby="address-modal-title"
      onClick={(e) => {
        if (e.target === e.currentTarget && !submitting) onCancel();
      }}
    >
      <form
        ref={dialogRef}
        tabIndex={-1}
        onSubmit={handleSubmit}
        className="w-full max-w-lg rounded-3xl bg-surface-lowest border-2 border-border-ink paper-card p-6 space-y-4 my-auto focus:outline-none"
      >
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-3">
            <span className="w-10 h-10 rounded-xl bg-primary-container text-primary border border-border-ink flex items-center justify-center shrink-0">
              <MapPin className="w-5 h-5" />
            </span>
            <div>
              <h2
                id="address-modal-title"
                className="font-headline font-bold text-[24px] leading-7"
              >
                {isEditing ? "Edit address" : "Add new address"}
              </h2>
              <p className="text-[12px] text-on-surface-variant">
                {isEditing
                  ? "Update delivery details for your saved address."
                  : "Enter delivery details for your saved address."}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onCancel}
            disabled={submitting}
            aria-label="Close address modal"
            className="w-8 h-8 rounded-full border border-border-ink hover:bg-surface-low flex items-center justify-center cursor-pointer disabled:opacity-50"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="grid sm:grid-cols-2 gap-3.5">
          <div className="space-y-1">
            <label
              htmlFor="addr-flat"
              className="text-[12px] font-semibold text-on-surface"
            >
              Flat / House no. *
            </label>
            <input
              id="addr-flat"
              type="text"
              value={flatNo}
              onChange={(e) => setFlatNo(e.target.value)}
              disabled={submitting}
              placeholder="Flat 302"
              className="w-full px-3 py-2 rounded-lg bg-surface-low border-[1.5px] border-border-ink text-[14px] focus:outline-none focus:ring-2 focus:ring-primary/40"
            />
          </div>

          <div className="space-y-1">
            <label
              htmlFor="addr-building"
              className="text-[12px] font-semibold text-on-surface"
            >
              Apartment / Building
            </label>
            <input
              id="addr-building"
              type="text"
              value={building}
              onChange={(e) => setBuilding(e.target.value)}
              disabled={submitting}
              placeholder="Maple Residency"
              className="w-full px-3 py-2 rounded-lg bg-surface-low border-[1.5px] border-border-ink text-[14px] focus:outline-none focus:ring-2 focus:ring-primary/40"
            />
          </div>

          <div className="space-y-1">
            <label
              htmlFor="addr-street"
              className="text-[12px] font-semibold text-on-surface"
            >
              Street
            </label>
            <input
              id="addr-street"
              type="text"
              value={street}
              onChange={(e) => setStreet(e.target.value)}
              disabled={submitting}
              placeholder="100 Feet Road"
              className="w-full px-3 py-2 rounded-lg bg-surface-low border-[1.5px] border-border-ink text-[14px] focus:outline-none focus:ring-2 focus:ring-primary/40"
            />
          </div>

          <div className="space-y-1">
            <label
              htmlFor="addr-area"
              className="text-[12px] font-semibold text-on-surface"
            >
              Area / Locality *
            </label>
            <input
              id="addr-area"
              type="text"
              value={area}
              onChange={(e) => setArea(e.target.value)}
              disabled={submitting}
              placeholder="HSR Layout, Sector 2"
              className="w-full px-3 py-2 rounded-lg bg-surface-low border-[1.5px] border-border-ink text-[14px] focus:outline-none focus:ring-2 focus:ring-primary/40"
            />
          </div>

          <div className="space-y-1">
            <label
              htmlFor="addr-landmark"
              className="text-[12px] font-semibold text-on-surface"
            >
              Landmark
            </label>
            <input
              id="addr-landmark"
              type="text"
              value={landmark}
              onChange={(e) => setLandmark(e.target.value)}
              disabled={submitting}
              placeholder="Near BDA Complex"
              className="w-full px-3 py-2 rounded-lg bg-surface-low border-[1.5px] border-border-ink text-[14px] focus:outline-none focus:ring-2 focus:ring-primary/40"
            />
          </div>

          <div className="space-y-1">
            <label
              htmlFor="addr-pincode"
              className="text-[12px] font-semibold text-on-surface"
            >
              Pincode
            </label>
            <input
              id="addr-pincode"
              type="text"
              inputMode="numeric"
              maxLength={12}
              value={pincode}
              onChange={(e) => setPincode(e.target.value)}
              disabled={submitting}
              placeholder="560038"
              className="w-full px-3 py-2 rounded-lg bg-surface-low border-[1.5px] border-border-ink text-[14px] font-mono focus:outline-none focus:ring-2 focus:ring-primary/40"
            />
          </div>

          <div className="space-y-1">
            <label
              htmlFor="addr-city"
              className="text-[12px] font-semibold text-on-surface"
            >
              City *
            </label>
            <select
              id="addr-city"
              value={city}
              onChange={(e) => setCity(e.target.value)}
              disabled={submitting}
              className="w-full px-3 py-2 rounded-lg bg-surface-low border-[1.5px] border-border-ink text-[14px] focus:outline-none focus:ring-2 focus:ring-primary/40"
            >
              {SUPPORTED_CITIES.map((c) => (
                <option key={c.name} value={c.name}>
                  {c.label}
                </option>
              ))}
            </select>
          </div>

          <div className="space-y-1">
            <label
              htmlFor="addr-phone"
              className="text-[12px] font-semibold text-on-surface"
            >
              Contact phone number *
            </label>
            <input
              id="addr-phone"
              type="tel"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              disabled={submitting}
              placeholder="+91 98765 43210"
              className="w-full px-3 py-2 rounded-lg bg-surface-low border-[1.5px] border-border-ink text-[14px] font-mono focus:outline-none focus:ring-2 focus:ring-primary/40"
            />
          </div>
        </div>

        <div className="space-y-1.5">
          <span className="text-[12px] font-semibold text-on-surface block">
            Type of address
          </span>
          <div className="flex flex-wrap gap-2">
            {ADDRESS_LABELS.map(({ id, icon: Icon }) => {
              const active = label === id;
              return (
                <button
                  key={id}
                  type="button"
                  disabled={submitting}
                  onClick={() => setLabel(id)}
                  className={cn(
                    "inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full border text-[13px] font-semibold cursor-pointer transition-colors",
                    active
                      ? "bg-primary text-on-primary border-border-ink paper-card-sm"
                      : "bg-surface-lowest text-on-surface border-outline-variant hover:border-border-ink",
                  )}
                >
                  <Icon className="w-3.5 h-3.5" />
                  {id}
                </button>
              );
            })}
          </div>
        </div>

        {displayError && (
          <p className="text-[12px] font-semibold text-error bg-error-container border border-error rounded-lg px-3 py-2">
            {displayError}
          </p>
        )}

        <div className="flex items-center justify-end gap-2.5 pt-2">
          <button
            type="button"
            onClick={onCancel}
            disabled={submitting}
            className="px-5 py-2.5 rounded-full bg-surface-lowest border border-border-ink paper-card-sm text-[13px] font-semibold hover:bg-surface-low cursor-pointer disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={submitting}
            className="inline-flex items-center gap-1.5 px-5 py-2.5 rounded-full bg-primary text-on-primary border-2 border-border-ink paper-card-sm text-[13px] font-semibold hover:opacity-95 cursor-pointer disabled:opacity-50"
          >
            {submitting ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : (
              <Check className="w-4 h-4" />
            )}
            {isEditing ? "Save changes" : "Add address"}
          </button>
        </div>
      </form>
    </div>
  );
}

export function AddressModal(props: AddressModalProps) {
  if (!props.open) return null;
  const key = props.editingAddress?.id ?? "new-address";
  return <AddressModalBody key={key} {...props} />;
}
