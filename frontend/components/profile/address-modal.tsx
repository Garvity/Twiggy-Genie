"use client";

import { useEffect, useRef, useState } from "react";
import { Briefcase, Check, Home, Loader2, MapPin, X } from "lucide-react";
import { useDialogFocus } from "@/components/hooks/use-dialog-focus";
import { LocationPicker, type PickedCoords } from "@/components/profile/location-picker";
import { api } from "@/lib/api";
import { mergeReverseGeocoded } from "@/lib/address";
import { validateManualCoordinates } from "@/lib/geo";
import { CITY_BY_NAME, SUPPORTED_CITIES } from "@/lib/constants";
import type { AddressCreate, AddressLabel, AddressOut } from "@/lib/types";
import { cn } from "@/lib/utils";

/** State shown beside the city select (derived, matching the backend's city→state map). */
const CITY_STATE: Record<string, string> = {
  Bengaluru: "Karnataka",
  Chennai: "Tamil Nadu",
  Delhi: "Delhi",
  Hyderabad: "Telangana",
  Mumbai: "Maharashtra",
  Pune: "Maharashtra",
};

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
  const areaRef = useRef(area);
  const pincodeRef = useRef(editingAddress?.pincode ?? "");
  const streetRef = useRef(editingAddress?.street ?? "");
  const [landmark, setLandmark] = useState(editingAddress?.landmark ?? "");
  const [pincode, setPincode] = useState(editingAddress?.pincode ?? "");
  const [city, setCity] = useState(
    editingAddress?.city || defaultCity || SUPPORTED_CITIES[0].name,
  );
  const [phone, setPhone] = useState(editingAddress?.phone ?? "");
  const [validationError, setValidationError] = useState<string | null>(null);
  const dialogRef = useDialogFocus<HTMLFormElement>(onCancel, submitting);

  // Mirror the text fields into refs so async geocoding never reads a stale value.
  useEffect(() => {
    areaRef.current = area;
  }, [area]);
  useEffect(() => {
    pincodeRef.current = pincode;
  }, [pincode]);
  useEffect(() => {
    streetRef.current = street;
  }, [street]);

  // Map-selected coordinates. A fresh pick must be explicitly confirmed before saving.
  const initialCoords: PickedCoords | null =
    typeof editingAddress?.lat === "number" && typeof editingAddress?.lng === "number"
      ? { lat: editingAddress.lat, lng: editingAddress.lng }
      : null;
  const [coords, setCoords] = useState<PickedCoords | null>(initialCoords);
  const [coordsConfirmed, setCoordsConfirmed] = useState<boolean>(Boolean(initialCoords));
  const [coordsPicked, setCoordsPicked] = useState(false);
  const [resolvedLabel, setResolvedLabel] = useState<string | null>(null);
  const [latText, setLatText] = useState(initialCoords ? initialCoords.lat.toFixed(6) : "");
  const [lngText, setLngText] = useState(initialCoords ? initialCoords.lng.toFixed(6) : "");

  const isEditing = Boolean(editingAddress);

  /** Reverse-geocode a chosen point and fill only fields the user left empty. */
  const fillFromGeocode = (next: PickedCoords) => {
    void api
      .reverseGeocode(next.lat, next.lng)
      .then((place) => {
        if (!place) return;
        setResolvedLabel(place.label);
        const merged = mergeReverseGeocoded(
          { area: areaRef.current, pincode: pincodeRef.current, street: streetRef.current },
          place,
        );
        setArea(merged.area);
        setPincode(merged.pincode);
        setStreet(merged.street);
      })
      .catch(() => {
        // Geocoder unavailable: the pin is still usable, the user can type the address.
      });
  };

  const handlePickCoords = (next: PickedCoords) => {
    setCoords(next);
    setLatText(next.lat.toFixed(6));
    setLngText(next.lng.toFixed(6));
    setCoordsConfirmed(false);
    setCoordsPicked(true);
    setResolvedLabel(null);
    fillFromGeocode(next);
  };

  /**
   * Typed latitude/longitude. A valid pair moves the pin and refreshes the
   * reverse-geocoded hint; an invalid pair only updates the text so the user can
   * finish typing — saving is blocked until it validates.
   */
  const handleManualCoords = (nextLat: string, nextLng: string) => {
    setLatText(nextLat);
    setLngText(nextLng);
    const check = validateManualCoordinates(nextLat, nextLng, CITY_BY_NAME[city] ?? null);
    if (!check.ok) return;
    if (!check.coords) {
      setCoords(null);
      setCoordsPicked(false);
      setCoordsConfirmed(false);
      setResolvedLabel(null);
      return;
    }
    setCoords(check.coords);
    setCoordsPicked(true);
    setCoordsConfirmed(false);
    setResolvedLabel(null);
    fillFromGeocode(check.coords);
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!flatNo.trim()) {
      setValidationError("Please enter a flat or house number.");
      return;
    }
    const manualCheck = validateManualCoordinates(
      latText,
      lngText,
      CITY_BY_NAME[city] ?? null,
    );
    if (!manualCheck.ok) {
      setValidationError(manualCheck.error ?? "Please check the latitude and longitude.");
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
    if (coords && coordsPicked && !coordsConfirmed) {
      setValidationError("Please confirm your pinned location before saving.");
      return;
    }
    setValidationError(null);
    const cityInfo = CITY_BY_NAME[city] ?? SUPPORTED_CITIES[0];
    const shouldSendCityCoords = !editingAddress || editingAddress.city !== cityInfo.name;
    // Typed coordinates win over whatever the map last reported.
    const resolved = manualCheck.coords ?? coords;
    const finalCoords =
      resolved ?? (shouldSendCityCoords ? { lat: cityInfo.lat, lng: cityInfo.lng } : null);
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
      ...(finalCoords ? { lat: finalCoords.lat, lng: finalCoords.lng } : {}),
    });
  };

  const displayError = validationError ?? error;
  const manualCoordCheck = validateManualCoordinates(
    latText,
    lngText,
    CITY_BY_NAME[city] ?? null,
  );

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
              htmlFor="addr-state"
              className="text-[12px] font-semibold text-on-surface"
            >
              State
            </label>
            <input
              id="addr-state"
              type="text"
              value={CITY_STATE[city] ?? ""}
              readOnly
              disabled={submitting}
              aria-readonly="true"
              className="w-full px-3 py-2 rounded-lg bg-surface-low/60 border-[1.5px] border-outline-variant text-[14px] text-on-surface-variant"
            />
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

        <div className="space-y-2">
          <span className="text-[12px] font-semibold text-on-surface block">
            Pin your exact location
          </span>
          <LocationPicker
            city={city}
            value={coords}
            disabled={submitting}
            onChange={handlePickCoords}
          />

          <div className="grid sm:grid-cols-2 gap-3.5">
            <div className="space-y-1">
              <label
                htmlFor="addr-lat"
                className="text-[12px] font-semibold text-on-surface"
              >
                Latitude
              </label>
              <input
                id="addr-lat"
                type="text"
                inputMode="decimal"
                value={latText}
                onChange={(e) => handleManualCoords(e.target.value, lngText)}
                disabled={submitting}
                placeholder="12.9121"
                className="w-full px-3 py-2 rounded-lg bg-surface-low border-[1.5px] border-border-ink text-[14px] font-mono focus:outline-none focus:ring-2 focus:ring-primary/40"
              />
            </div>
            <div className="space-y-1">
              <label
                htmlFor="addr-lng"
                className="text-[12px] font-semibold text-on-surface"
              >
                Longitude
              </label>
              <input
                id="addr-lng"
                type="text"
                inputMode="decimal"
                value={lngText}
                onChange={(e) => handleManualCoords(latText, e.target.value)}
                disabled={submitting}
                placeholder="77.6446"
                className="w-full px-3 py-2 rounded-lg bg-surface-low border-[1.5px] border-border-ink text-[14px] font-mono focus:outline-none focus:ring-2 focus:ring-primary/40"
              />
            </div>
          </div>
          {manualCoordCheck.error && (
            <p className="text-[11px] font-medium text-error">{manualCoordCheck.error}</p>
          )}

          {coords && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-surface-low border border-outline-variant px-3 py-2">
              <div className="min-w-0">
                <p className="font-mono text-[12px] font-semibold">
                  {coords.lat.toFixed(6)}, {coords.lng.toFixed(6)}
                </p>
                {resolvedLabel && (
                  <p className="text-[11px] text-on-surface-variant truncate">
                    {resolvedLabel}
                  </p>
                )}
              </div>
              {coordsConfirmed ? (
                <span className="inline-flex items-center gap-1 text-[12px] font-semibold text-secondary">
                  <Check className="w-3.5 h-3.5" />
                  Location confirmed
                </span>
              ) : (
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => setCoordsConfirmed(true)}
                  className="px-3 py-1 rounded-full bg-primary text-on-primary border border-border-ink text-[12px] font-semibold cursor-pointer disabled:opacity-50"
                >
                  Confirm this location
                </button>
              )}
            </div>
          )}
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
