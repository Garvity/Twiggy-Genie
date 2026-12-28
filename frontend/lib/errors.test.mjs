import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  ApiError,
  describeLimitScope,
  formatRetryAfter,
  getStreamErrorCopy,
  parseRetryInfo,
  shouldRetryQuery,
} from "./errors.ts";

describe("parseRetryInfo", () => {
  it("reads retry hints from a REST error envelope's details", () => {
    const info = parseRetryInfo({
      scope: "account",
      limit: 60,
      window_seconds: 60,
      retry_after_seconds: 42,
    });
    assert.deepEqual(info, {
      retryAfterSeconds: 42,
      limit: 60,
      windowSeconds: 60,
      scope: "account",
    });
  });

  it("reads a nested { error: { details } } envelope too", () => {
    const info = parseRetryInfo({
      error: { details: { retry_after_seconds: "9", scope: "ip" } },
    });
    assert.equal(info.retryAfterSeconds, 9);
    assert.equal(info.scope, "ip");
  });

  it("leaves unknown durations null rather than inventing a countdown", () => {
    assert.deepEqual(parseRetryInfo(undefined), {
      retryAfterSeconds: null,
      limit: null,
      windowSeconds: null,
      scope: null,
    });
    assert.equal(parseRetryInfo({ retry_after_seconds: 0 }).retryAfterSeconds, null);
    assert.equal(parseRetryInfo({ retry_after_seconds: "soon" }).retryAfterSeconds, null);
    assert.equal(parseRetryInfo({ retry_after_seconds: -5 }).retryAfterSeconds, null);
  });

  it("ignores an unrecognised scope", () => {
    assert.equal(parseRetryInfo({ scope: "cosmic" }).scope, null);
  });
});

describe("limit scope copy", () => {
  it("distinguishes account, IP, and provider limits", () => {
    assert.match(describeLimitScope("account"), /account/i);
    assert.match(describeLimitScope("ip"), /network/i);
    assert.match(describeLimitScope("provider"), /AI provider/i);
    assert.equal(describeLimitScope(null), null);
  });
});

describe("formatRetryAfter", () => {
  it("formats seconds and minutes", () => {
    assert.equal(formatRetryAfter(1), "1 second");
    assert.equal(formatRetryAfter(42), "42 seconds");
    assert.equal(formatRetryAfter(60), "1 minute");
    assert.equal(formatRetryAfter(125), "3 minutes");
  });
});

describe("stream error copy", () => {
  it("has meaningful titles for each supported code", () => {
    for (const code of [
      "RATE_LIMITED",
      "LLM_QUOTA_EXHAUSTED",
      "SEARCH_LIMIT_REACHED",
      "PARTIAL_EXECUTION",
      "STREAM_ERROR",
      "AGENT_ERROR",
    ]) {
      const copy = getStreamErrorCopy(code);
      assert.ok(copy.title.length > 0, `${code} needs a title`);
      assert.ok(copy.hint.length > 0, `${code} needs a hint`);
    }
    assert.equal(getStreamErrorCopy(undefined).title, getStreamErrorCopy("AGENT_ERROR").title);
    assert.equal(getStreamErrorCopy("SOMETHING_ELSE").title, getStreamErrorCopy("AGENT_ERROR").title);
  });

  it("never tells users to start a new chat to dodge a limit", () => {
    for (const code of ["RATE_LIMITED", "LLM_QUOTA_EXHAUSTED"]) {
      const copy = getStreamErrorCopy(code);
      assert.doesNotMatch(copy.hint.toLowerCase(), /new chat|start over|new conversation/);
    }
  });
});

describe("shouldRetryQuery", () => {
  it("disables automatic retries for 429 and other 4xx responses", () => {
    assert.equal(shouldRetryQuery(0, new ApiError(429, "RATE_LIMITED", "slow down")), false);
    assert.equal(shouldRetryQuery(0, new ApiError(403, "FORBIDDEN", "nope")), false);
    assert.equal(shouldRetryQuery(0, new ApiError(422, "VALIDATION_ERROR", "bad")), false);
  });

  it("keeps one retry for transient failures and network errors", () => {
    assert.equal(shouldRetryQuery(0, new ApiError(500, "INTERNAL_ERROR", "boom")), true);
    assert.equal(shouldRetryQuery(1, new ApiError(500, "INTERNAL_ERROR", "boom")), false);
    assert.equal(shouldRetryQuery(0, new ApiError(0, "NETWORK_ERROR", "offline")), true);
    assert.equal(shouldRetryQuery(0, new Error("generic")), true);
  });
});
