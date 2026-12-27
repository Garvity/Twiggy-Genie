import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { evaluatePassword, validateNewPassword } from "./password.ts";

describe("password policy (8-64, upper, lower, number, special)", () => {
  it("accepts a strong password", () => {
    const res = evaluatePassword("Twiggy@2026");
    assert.equal(res.valid, true);
    assert.equal(res.errors.length, 0);
    assert.equal(validateNewPassword("Twiggy@2026"), null);
  });

  it("rejects passwords shorter than 8 or longer than 64 characters", () => {
    assert.equal(evaluatePassword("Ab1!xyz").valid, false);
    assert.equal(evaluatePassword("Ab1!xyza").valid, true);
    assert.equal(evaluatePassword("Ab1!" + "a".repeat(60)).valid, true);
    assert.equal(evaluatePassword("Ab1!" + "a".repeat(61)).valid, false);
    assert.match(validateNewPassword("Ab1!" + "a".repeat(61)) ?? "", /at most 64/);
  });

  it("requires uppercase, lowercase, number, and special character", () => {
    assert.equal(evaluatePassword("twiggy@2026").valid, false);
    assert.equal(evaluatePassword("TWIGGY@2026").valid, false);
    assert.equal(evaluatePassword("Twiggy@abcd").valid, false);
    assert.equal(evaluatePassword("Twiggy2026").valid, false);
    assert.equal(evaluatePassword("Twiggy 2026").valid, false);
  });

  it("returns clear human-readable errors for missing rules", () => {
    const msg = validateNewPassword("weak") ?? "";
    assert.match(msg, /8–64 characters/);
    assert.match(msg, /uppercase/);
    assert.match(msg, /number/);
    assert.match(msg, /special character/);
  });
});
