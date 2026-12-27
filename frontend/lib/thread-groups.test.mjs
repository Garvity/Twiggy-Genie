import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  formatThreadDateTime,
  getThreadGroupLabel,
  groupThreadsByDate,
} from "./thread-groups.ts";

describe("thread date grouping and formatting", () => {
  it("groups conversations accurately around midnight in Asia/Kolkata", () => {
    // 2026-12-27 00:10 IST = 2026-12-26 18:40 UTC
    const now = new Date("2026-12-26T18:40:00Z");
    const tz = "Asia/Kolkata";

    // 2026-12-27 00:01 IST -> Today
    assert.equal(getThreadGroupLabel("2026-12-26T18:31:00Z", now, tz), "Today");
    // 2026-12-26 23:59 IST -> Yesterday (same UTC date, different IST day!)
    assert.equal(getThreadGroupLabel("2026-12-26T18:29:00Z", now, tz), "Yesterday");
    // Same timestamp in UTC is still Today
    assert.equal(getThreadGroupLabel("2026-12-26T18:29:00Z", now, "UTC"), "Today");
  });

  it("handles month and year boundaries accurately", () => {
    // 2027-01-01 00:05 IST = 2026-12-31 18:35 UTC
    const now = new Date("2026-12-31T18:35:00Z");
    const tz = "Asia/Kolkata";

    // 2026-12-31 23:59 IST -> Yesterday across year boundary
    assert.equal(getThreadGroupLabel("2026-12-31T18:29:00Z", now, tz), "Yesterday");
    // 2026-12-25 -> 7 days ago -> Previous 7 Days
    assert.equal(getThreadGroupLabel("2026-12-25T10:00:00+05:30", now, tz), "Previous 7 Days");
    // 2026-12-24 -> 8 days ago -> Previous 30 Days
    assert.equal(getThreadGroupLabel("2026-12-24T10:00:00+05:30", now, tz), "Previous 30 Days");
    // 2026-12-02 -> 30 days ago -> Previous 30 Days
    assert.equal(getThreadGroupLabel("2026-12-02T10:00:00+05:30", now, tz), "Previous 30 Days");
    // 2026-12-01 -> 31 days ago -> Older
    assert.equal(getThreadGroupLabel("2026-12-01T10:00:00+05:30", now, tz), "Older");

    // Month boundary (March 1 -> Feb 28 non-leap year)
    const marchFirst = new Date("2026-03-01T09:00:00+05:30");
    assert.equal(getThreadGroupLabel("2026-02-28T23:50:00+05:30", marchFirst, tz), "Yesterday");
  });

  it("omits empty groups and sorts threads newest-first within each group", () => {
    const now = new Date("2026-12-27T12:00:00+05:30");
    const tz = "Asia/Kolkata";
    const groups = groupThreadsByDate(
      [
        { id: "old", updatedAt: "2026-10-01T10:00:00+05:30" },
        { id: "today-early", updatedAt: "2026-12-27T08:00:00+05:30" },
        { id: "today-late", updatedAt: "2026-12-27T11:30:00+05:30" },
        { id: "bad-date", updatedAt: "not-a-date" },
        { id: "week", updatedAt: "2026-12-23T12:00:00+05:30" },
      ],
      now,
      tz,
    );

    assert.deepEqual(
      groups.map((g) => g.label),
      ["Today", "Previous 7 Days", "Older"],
    );
    assert.deepEqual(
      groups[0].threads.map((t) => t.id),
      ["today-late", "today-early"],
    );
    assert.deepEqual(
      groups[2].threads.map((t) => t.id),
      ["old", "bad-date"],
    );
  });

  it("formats weekday, date, year, and time cleanly", () => {
    const formatted = formatThreadDateTime("2026-12-27T06:49:00Z", {
      timeZone: "Asia/Kolkata",
      locale: "en-IN",
    });
    assert.match(formatted, /Sun/);
    assert.match(formatted, /27/);
    assert.match(formatted, /Dec/);
    assert.match(formatted, /2026/);
    assert.match(formatted, /12:19/);
    assert.equal(formatThreadDateTime("invalid"), "Unknown date");
  });
});
