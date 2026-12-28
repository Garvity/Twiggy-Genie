import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { formatDistanceLabel } from "./distance.ts";

describe("formatDistanceLabel", () => {
  it("prefers the routed distance and labels it as a drive", () => {
    const label = formatDistanceLabel({ distance_km: 1.8, road_distance_km: 2.4 });
    assert.equal(label.kind, "road");
    assert.equal(label.text, "2.4 km drive");
    assert.equal(label.km, 2.4);
  });

  it("never presents a straight-line distance as a road distance", () => {
    const label = formatDistanceLabel({ distance_km: 1.8 });
    assert.equal(label.kind, "straight");
    assert.equal(label.text, "1.8 km straight-line");
    assert.doesNotMatch(label.text, /drive|road/i);
  });

  it("falls back to straight-line when routing returned null", () => {
    const label = formatDistanceLabel({ distance_km: 1.8, road_distance_km: null });
    assert.equal(label.kind, "straight");
  });

  it("returns an empty label when no distance is known", () => {
    assert.deepEqual(formatDistanceLabel({ distance_km: null }), {
      text: "",
      kind: "none",
      km: null,
    });
  });

  it("ignores non-finite and negative values", () => {
    assert.equal(
      formatDistanceLabel({ distance_km: 2, road_distance_km: Number.NaN }).kind,
      "straight",
    );
    assert.equal(formatDistanceLabel({ distance_km: -1, road_distance_km: -2 }).kind, "none");
  });
});
