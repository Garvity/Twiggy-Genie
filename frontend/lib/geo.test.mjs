import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { haversineKm, inCoordinateRange, parseCoordinate, validateManualCoordinates } from "./geo.ts";

const BENGALURU = { name: "Bengaluru", lat: 12.9716, lng: 77.5946 };

describe("parseCoordinate", () => {
  it("parses plain numbers and rejects junk", () => {
    assert.equal(parseCoordinate("12.9121"), 12.9121);
    assert.equal(parseCoordinate(" -77.6 "), -77.6);
    assert.ok(Number.isNaN(parseCoordinate("12.9abc")));
    assert.ok(Number.isNaN(parseCoordinate("12,9")));
    assert.equal(parseCoordinate(""), null);
  });

  it("checks the valid latitude/longitude ranges", () => {
    assert.equal(inCoordinateRange(12.9, 77.6), true);
    assert.equal(inCoordinateRange(-90, -180), true);
    assert.equal(inCoordinateRange(91, 77.6), false);
    assert.equal(inCoordinateRange(12.9, 181), false);
    assert.equal(inCoordinateRange(Number.NaN, 77.6), false);
  });
});

describe("validateManualCoordinates", () => {
  it("accepts an empty pair (the pin is optional)", () => {
    assert.deepEqual(validateManualCoordinates("", "", BENGALURU), { ok: true });
  });

  it("accepts a real point inside the selected city", () => {
    const res = validateManualCoordinates("12.9121", "77.6446", BENGALURU);
    assert.equal(res.ok, true);
    assert.deepEqual(res.coords, { lat: 12.9121, lng: 77.6446 });
  });

  it("requires both latitude and longitude", () => {
    const onlyLat = validateManualCoordinates("12.9121", "", BENGALURU);
    assert.equal(onlyLat.ok, false);
    assert.match(onlyLat.error ?? "", /both/i);

    const onlyLng = validateManualCoordinates("", "77.6446", BENGALURU);
    assert.equal(onlyLng.ok, false);
  });

  it("rejects non-numeric and out-of-range input", () => {
    assert.equal(validateManualCoordinates("abc", "77.6", BENGALURU).ok, false);
    assert.equal(validateManualCoordinates("12.9abc", "77.6", BENGALURU).ok, false);
    const tooFarNorth = validateManualCoordinates("95", "77.6", BENGALURU);
    assert.equal(tooFarNorth.ok, false);
    assert.match(tooFarNorth.error ?? "", /between -90 and 90/);
    assert.equal(validateManualCoordinates("12.9", "200", BENGALURU).ok, false);
  });

  it("rejects a point that is far outside the selected city", () => {
    // Mumbai coordinates while the city is Bengaluru.
    const res = validateManualCoordinates("19.076", "72.8777", BENGALURU);
    assert.equal(res.ok, false);
    assert.match(res.error ?? "", /km from Bengaluru/);
  });

  it("computes great-circle distance for the city check", () => {
    const km = haversineKm(
      { lat: 12.9716, lng: 77.5946 },
      { lat: 12.9121, lng: 77.6446 },
    );
    assert.ok(km > 5 && km < 10, `expected ~7 km, got ${km}`);
  });
});
