import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { mergeReverseGeocoded } from "./address.ts";

const place = {
  label: "HSR Layout, Bengaluru",
  address_line: "27th Main Rd, HSR Layout",
  area: "HSR Layout",
  city: "Bengaluru",
  state: "Karnataka",
  pincode: "560102",
  lat: 12.9121,
  lng: 77.6446,
};

describe("mergeReverseGeocoded", () => {
  it("fills fields the user left empty", () => {
    const merged = mergeReverseGeocoded(
      { area: "", pincode: "", street: "" },
      place,
    );
    assert.deepEqual(merged, {
      area: "HSR Layout",
      pincode: "560102",
      street: "27th Main Rd, HSR Layout",
    });
  });

  it("never overwrites a manually entered area, pincode or street", () => {
    const merged = mergeReverseGeocoded(
      { area: "My Layout", pincode: "560001", street: "My Street" },
      place,
    );
    assert.deepEqual(merged, {
      area: "My Layout",
      pincode: "560001",
      street: "My Street",
    });
  });

  it("only fills the fields that are empty", () => {
    const merged = mergeReverseGeocoded(
      { area: "My Layout", pincode: "", street: "My Street" },
      place,
    );
    assert.deepEqual(merged, {
      area: "My Layout",
      pincode: "560102",
      street: "My Street",
    });
  });

  it("treats whitespace-only input as empty", () => {
    const merged = mergeReverseGeocoded({ area: "   ", pincode: " ", street: "" }, place);
    assert.equal(merged.area, "HSR Layout");
    assert.equal(merged.pincode, "560102");
  });

  it("is a no-op when reverse geocoding returned nothing", () => {
    const current = { area: "My Layout", pincode: "560001", street: "My Street" };
    assert.deepEqual(mergeReverseGeocoded(current, null), current);
  });

  it("keeps the user's values when the provider has no data for a field", () => {
    const merged = mergeReverseGeocoded(
      { area: "", pincode: "", street: "" },
      { area: "", pincode: "", address_line: "" },
    );
    assert.deepEqual(merged, { area: "", pincode: "", street: "" });
  });
});
