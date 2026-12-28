/**
 * Distance labels for restaurant cards.
 *
 * `road_distance_km` comes from the routing provider and `distance_km` is always the
 * straight-line Haversine figure, so a great-circle number is never shown as a road
 * distance.
 */
export interface DistanceSource {
  distance_km: number | null;
  road_distance_km?: number | null;
}

export interface DistanceLabel {
  /** Short human label, e.g. "2.1 km drive" or "1.8 km straight-line". */
  text: string;
  kind: "road" | "straight" | "none";
  km: number | null;
}

export function formatDistanceLabel(source: DistanceSource): DistanceLabel {
  const road = source.road_distance_km;
  if (typeof road === "number" && Number.isFinite(road) && road >= 0) {
    return { text: `${road.toFixed(1)} km drive`, kind: "road", km: road };
  }
  const straight = source.distance_km;
  if (typeof straight === "number" && Number.isFinite(straight) && straight >= 0) {
    return { text: `${straight.toFixed(1)} km straight-line`, kind: "straight", km: straight };
  }
  return { text: "", kind: "none", km: null };
}
