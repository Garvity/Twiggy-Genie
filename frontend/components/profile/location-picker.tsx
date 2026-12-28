"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Crosshair, Loader2, MapPin, Search } from "lucide-react";
import type { Map as LeafletMap, Marker as LeafletMarker } from "leaflet";
import { api } from "@/lib/api";
import { CITY_BY_NAME } from "@/lib/constants";
import { isApiError } from "@/lib/errors";
import type { PlaceResult } from "@/lib/types";
import { cn } from "@/lib/utils";
import "leaflet/dist/leaflet.css";

export interface PickedCoords {
  lat: number;
  lng: number;
}

export type PickSource = "map" | "search" | "device" | "initial";

interface LocationPickerProps {
  city: string;
  value: PickedCoords | null;
  disabled?: boolean;
  onChange: (coords: PickedCoords, source: PickSource) => void;
}

interface TileConfig {
  url: string;
  attribution: string;
  maxZoom: number;
}

/**
 * Map tiles come from Geoapify when a browser key is configured (origin-restricted
 * public key), otherwise we fall back to the public OpenStreetMap tile server with
 * proper attribution — acceptable for local development, not for production volume.
 */
function tileConfig(): TileConfig {
  const apiKey = (process.env.NEXT_PUBLIC_GEOAPIFY_API_KEY ?? "").trim();
  if (apiKey) {
    return {
      url: `https://maps.geoapify.com/v1/tile/osm-bright/{z}/{x}/{y}.png?apiKey=${apiKey}`,
      attribution:
        'Powered by <a href="https://www.geoapify.com/" target="_blank" rel="noreferrer">Geoapify</a> | ' +
        'Map data &copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a> contributors',
      maxZoom: 20,
    };
  }
  return {
    url: "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
    attribution:
      '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a> contributors',
    maxZoom: 19,
  };
}

/**
 * Leaflet's default marker is an <img> pointing at a relative image path that
 * bundlers do not rewrite, so it renders as a broken icon. An inline SVG divIcon
 * needs no asset resolution at all.
 */
const PIN_SVG = `
<svg xmlns="http://www.w3.org/2000/svg" width="32" height="40" viewBox="0 0 24 30" aria-hidden="true">
  <path d="M12 1C5.9 1 1 5.9 1 12c0 8.2 11 17 11 17s11-8.8 11-17c0-6.1-4.9-11-11-11z"
        fill="#1f2937" stroke="#ffffff" stroke-width="1.5" />
  <circle cx="12" cy="12" r="4.2" fill="#ffffff" />
</svg>`;

function cityCenter(city: string): PickedCoords {
  const info = CITY_BY_NAME[city];
  return info ? { lat: info.lat, lng: info.lng } : { lat: 12.9716, lng: 77.5946 };
}

/**
 * Interactive map picker for the delivery address.
 *
 * The user can search for a locality, drop/drag the pin, or use their current
 * device location. The component only reports coordinates upward — the parent
 * decides what to do with them and must ask the user to confirm before saving.
 */
export function LocationPicker({ city, value, disabled = false, onChange }: LocationPickerProps) {
  const mapElRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<LeafletMap | null>(null);
  const markerRef = useRef<LeafletMarker | null>(null);
  const leafletRef = useRef<typeof import("leaflet") | null>(null);
  const onChangeRef = useRef(onChange);
  useEffect(() => {
    onChangeRef.current = onChange;
  }, [onChange]);

  const [mapReady, setMapReady] = useState(false);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<PlaceResult[]>([]);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [locating, setLocating] = useState(false);
  const [geoError, setGeoError] = useState<string | null>(null);

  const setMarker = useCallback((coords: PickedCoords, recenter: boolean) => {
    const L = leafletRef.current;
    const map = mapRef.current;
    if (!L || !map) return;
    if (!markerRef.current) {
      const icon = L.divIcon({
        className: "twiggy-location-pin",
        html: PIN_SVG,
        iconSize: [32, 40],
        iconAnchor: [16, 40],
      });
      const marker = L.marker([coords.lat, coords.lng], {
        draggable: !disabled,
        icon,
        keyboard: true,
      }).addTo(map);
      marker.on("dragend", () => {
        const pos = marker.getLatLng();
        onChangeRef.current({ lat: Number(pos.lat.toFixed(6)), lng: Number(pos.lng.toFixed(6)) }, "map");
      });
      markerRef.current = marker;
    } else {
      markerRef.current.setLatLng([coords.lat, coords.lng]);
    }
    if (recenter) map.setView([coords.lat, coords.lng], Math.max(map.getZoom(), 15));
  }, [disabled]);

  // Initialise the map once (dynamic import keeps Leaflet out of the server render).
  useEffect(() => {
    let cancelled = false;
    (async () => {
      const L = (await import("leaflet")).default;
      if (cancelled || !mapElRef.current || mapRef.current) return;
      leafletRef.current = L;
      const start = value ?? cityCenter(city);
      const map = L.map(mapElRef.current, {
        center: [start.lat, start.lng],
        zoom: value ? 15 : 12,
        scrollWheelZoom: false,
      });
      const tiles = tileConfig();
      L.tileLayer(tiles.url, {
        attribution: tiles.attribution,
        maxZoom: tiles.maxZoom,
      }).addTo(map);
      map.on("click", (e) => {
        if (disabled) return;
        onChangeRef.current(
          { lat: Number(e.latlng.lat.toFixed(6)), lng: Number(e.latlng.lng.toFixed(6)) },
          "map",
        );
      });
      mapRef.current = map;
      setMapReady(true);
    })();
    return () => {
      cancelled = true;
      mapRef.current?.remove();
      mapRef.current = null;
      markerRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- map is created once
  }, []);

  // Keep the pin and the map view in sync with the selected coordinates.
  useEffect(() => {
    if (!mapReady) return;
    if (value) setMarker(value, true);
  }, [mapReady, value, setMarker]);

  // Re-centre on the user's city when they switch city without a pin yet.
  useEffect(() => {
    if (!mapReady || value) return;
    const center = cityCenter(city);
    mapRef.current?.setView([center.lat, center.lng], 12);
  }, [mapReady, city, value]);

  // Debounced locality/address search against the backend proxy.
  useEffect(() => {
    const text = query.trim();
    let cancelled = false;
    const timer = window.setTimeout(() => {
      if (text.length < 3) {
        setResults([]);
        setSearchError(null);
        setSearching(false);
        return;
      }
      setSearching(true);
      api
        .searchPlaces(text, city)
        .then((res) => {
          if (cancelled) return;
          setResults(Array.isArray(res.results) ? res.results : []);
          setSearchError(
            (res.results ?? []).length === 0
              ? "No matches found. You can also drag the pin on the map."
              : null,
          );
        })
        .catch((err) => {
          if (cancelled) return;
          setResults([]);
          setSearchError(
            isApiError(err)
              ? err.message
              : "Address search is unavailable right now. You can still drag the pin.",
          );
        })
        .finally(() => {
          if (!cancelled) setSearching(false);
        });
    }, 350);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [query, city]);

  const handleUseCurrentLocation = () => {
    setGeoError(null);
    if (typeof navigator === "undefined" || !navigator.geolocation) {
      setGeoError("This browser does not support location access. Drag the pin instead.");
      return;
    }
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setLocating(false);
        onChange(
          {
            lat: Number(pos.coords.latitude.toFixed(6)),
            lng: Number(pos.coords.longitude.toFixed(6)),
          },
          "device",
        );
        setResults([]);
        setQuery("");
      },
      (err) => {
        setLocating(false);
        if (err.code === err.PERMISSION_DENIED) {
          setGeoError(
            "Location permission was denied. Allow it in your browser, or search and drag the pin instead.",
          );
        } else if (err.code === err.TIMEOUT) {
          setGeoError("Location lookup timed out. Please try again or pick the pin manually.");
        } else {
          setGeoError("Could not determine your location. Please pick the pin on the map.");
        }
      },
      { enableHighAccuracy: true, timeout: 10_000, maximumAge: 60_000 },
    );
  };

  const handlePickResult = (place: PlaceResult) => {
    setResults([]);
    setQuery(place.label);
    onChange({ lat: place.lat, lng: place.lng }, "search");
  };

  return (
    <div className="space-y-2">
      <div className="flex flex-col sm:flex-row gap-2">
        <label className="relative flex-1 inline-flex items-center">
          <Search className="w-4 h-4 text-on-surface-variant absolute left-3 pointer-events-none" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            disabled={disabled}
            aria-label="Search for your locality or address"
            placeholder="Search locality, building or street..."
            className="w-full pl-9 pr-3 py-2 rounded-lg bg-surface-low border-[1.5px] border-border-ink text-[14px] focus:outline-none focus:ring-2 focus:ring-primary/40"
          />
          {searching && (
            <Loader2 className="w-4 h-4 animate-spin text-primary absolute right-3" />
          )}
        </label>
        <button
          type="button"
          onClick={handleUseCurrentLocation}
          disabled={disabled || locating}
          className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-lg bg-surface-lowest border-[1.5px] border-border-ink paper-card-sm text-[13px] font-semibold hover:bg-surface-low cursor-pointer disabled:opacity-50 shrink-0"
        >
          {locating ? (
            <Loader2 className="w-4 h-4 animate-spin" />
          ) : (
            <Crosshair className="w-4 h-4" />
          )}
          Use my current location
        </button>
      </div>

      {results.length > 0 && (
        <ul className="rounded-lg border border-outline-variant bg-surface-lowest divide-y divide-outline-variant max-h-40 overflow-y-auto">
          {results.map((place) => (
            <li key={`${place.lat},${place.lng},${place.label}`}>
              <button
                type="button"
                onClick={() => handlePickResult(place)}
                className="w-full text-left px-3 py-2 text-[12px] hover:bg-surface-low cursor-pointer"
              >
                <span className="block font-semibold">{place.label}</span>
                {(place.area || place.city) && (
                  <span className="block text-on-surface-variant">
                    {[place.area, place.city, place.pincode].filter(Boolean).join(" · ")}
                  </span>
                )}
              </button>
            </li>
          ))}
        </ul>
      )}

      {(searchError || geoError) && (
        <p className="text-[12px] font-medium text-error bg-error-container border border-error rounded-lg px-3 py-2">
          {geoError ?? searchError}
        </p>
      )}

      <div
        ref={mapElRef}
        role="application"
        aria-label="Delivery location map. Drag the pin or click the map to set your exact location."
        className={cn(
          "w-full h-56 sm:h-64 rounded-xl border-[1.5px] border-border-ink overflow-hidden bg-surface-low",
          disabled && "opacity-60 pointer-events-none",
        )}
      />

      <p className="flex items-center gap-1.5 text-[11px] text-on-surface-variant">
        <MapPin className="w-3.5 h-3.5 text-primary shrink-0" />
        Drag the pin or tap the map to place your exact house. Search results only fill
        empty fields — your own details are never overwritten.
      </p>
    </div>
  );
}
