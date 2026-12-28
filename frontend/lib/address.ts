import type { PlaceResult } from "./types";

export interface AddressDraftFields {
  area: string;
  pincode: string;
  street: string;
}

function pickEmpty(current: string, incoming: string | undefined | null): string {
  const value = (incoming ?? "").trim();
  if (!value) return current;
  return current.trim() ? current : value;
}

/**
 * Merge reverse-geocoded address parts into what the user has typed.
 *
 * Automatic data only fills fields the user left empty — a manually entered
 * flat/house number, building, street or area is never overwritten.
 */
export function mergeReverseGeocoded(
  current: AddressDraftFields,
  place: Pick<PlaceResult, "area" | "pincode" | "address_line"> | null,
): AddressDraftFields {
  if (!place) return current;
  return {
    area: pickEmpty(current.area, place.area),
    pincode: pickEmpty(current.pincode, place.pincode),
    street: pickEmpty(current.street, place.address_line),
  };
}
