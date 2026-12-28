export interface PinnedCoords {
  lat: number;
  lng: number;
}

/** How far (km) a pin may sit from the selected city's centre to count as "in the city". */
export const MAX_CITY_PIN_DISTANCE_KM = 80;

const EARTH_RADIUS_KM = 6371;

function toRadians(deg: number): number {
  return (deg * Math.PI) / 180;
}

export function haversineKm(a: PinnedCoords, b: PinnedCoords): number {
  const dLat = toRadians(b.lat - a.lat);
  const dLng = toRadians(b.lng - a.lng);
  const h =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRadians(a.lat)) * Math.cos(toRadians(b.lat)) * Math.sin(dLng / 2) ** 2;
  return 2 * EARTH_RADIUS_KM * Math.asin(Math.sqrt(Math.min(1, h)));
}

export function parseCoordinate(raw: string): number | null {
  const text = raw.trim();
  if (!text) return null;
  // Reject "12.9abc" style input that parseFloat would happily accept.
  if (!/^-?\d+(\.\d+)?$/.test(text)) return Number.NaN;
  const value = Number(text);
  return Number.isFinite(value) ? value : Number.NaN;
}

export function inCoordinateRange(lat: number, lng: number): boolean {
  return Number.isFinite(lat) && Number.isFinite(lng) && lat >= -90 && lat <= 90 && lng >= -180 && lng <= 180;
}

export interface ManualCoordinateResult {
  ok: boolean;
  coords?: PinnedCoords;
  error?: string;
}

/**
 * Validate manually typed latitude/longitude.
 *
 * Empty input is allowed (the pin is optional — the city centroid is used). When a
 * value is entered it must be a real, in-range coordinate that sits within the
 * selected delivery city, so a typo can't silently place the user in the ocean.
 */
export interface CityAnchor {
  name: string;
  lat: number;
  lng: number;
}

export function validateManualCoordinates(
  latRaw: string,
  lngRaw: string,
  city: CityAnchor | null,
): ManualCoordinateResult {
  const latText = latRaw.trim();
  const lngText = lngRaw.trim();
  if (!latText && !lngText) return { ok: true };
  if (!latText || !lngText) {
    return { ok: false, error: "Enter both latitude and longitude, or leave both empty." };
  }

  const lat = parseCoordinate(latText);
  const lng = parseCoordinate(lngText);
  if (lat === null || lng === null || Number.isNaN(lat) || Number.isNaN(lng)) {
    return { ok: false, error: "Latitude and longitude must be plain numbers (e.g. 12.9121)." };
  }
  if (!inCoordinateRange(lat, lng)) {
    return {
      ok: false,
      error: "Latitude must be between -90 and 90, and longitude between -180 and 180.",
    };
  }

  if (city) {
    const distance = haversineKm({ lat, lng }, { lat: city.lat, lng: city.lng });
    if (distance > MAX_CITY_PIN_DISTANCE_KM) {
      return {
        ok: false,
        error: `That location is about ${Math.round(distance)} km from ${city.name}. Pick a point inside ${city.name}, or change the city.`,
      };
    }
  }

  return { ok: true, coords: { lat, lng } };
}
