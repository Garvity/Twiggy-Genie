import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  computeReconnectDelayMs,
  isTerminalOrderStatus,
  subscribeOrderEvents,
} from "./order-tracking.ts";

describe("order SSE tracking controller", () => {
  it("does not open a connection when initial status is already terminal", async () => {
    let calls = 0;
    const ac = new AbortController();
    await subscribeOrderEvents({
      orderId: "ord-1",
      token: "jwt",
      initialStatus: "DELIVERED",
      signal: ac.signal,
      streamFn: async () => {
        calls += 1;
      },
      onStatus: () => {},
    });
    assert.equal(calls, 0);
    assert.equal(isTerminalOrderStatus("CANCELLED"), true);
    assert.equal(isTerminalOrderStatus("PREPARING"), false);
  });

  it("continues across multiple SSE stream slices until DELIVERED (no arbitrary cap)", async () => {
    const slices = [
      ["PLACED"],
      ["ACCEPTED"],
      ["PREPARING"],
      ["PREPARING"],
      ["OUT_FOR_DELIVERY"],
      ["OUT_FOR_DELIVERY"],
      ["DELIVERED"],
    ];
    let callIdx = 0;
    const seen = [];
    const sleeps = [];
    const ac = new AbortController();

    await subscribeOrderEvents({
      orderId: "ord-long",
      token: "jwt",
      initialStatus: "PLACED",
      signal: ac.signal,
      streamFn: async (_path, opts) => {
        const batch = slices[callIdx++] ?? [];
        for (const status of batch) {
          opts.onEvent({ event: "status", data: JSON.stringify({ id: "ord-long", status }) });
        }
      },
      sleepFn: async (ms) => {
        sleeps.push(ms);
      },
      onStatus: (o) => seen.push(o.status),
    });

    assert.deepEqual(seen, [
      "PLACED",
      "ACCEPTED",
      "PREPARING",
      "OUT_FOR_DELIVERY",
      "DELIVERED",
    ]);
    assert.equal(callIdx, 7);
    assert.equal(sleeps.length, 6);
  });

  it("ignores keepalive comments and suppresses duplicate status across rollovers", async () => {
    const slices = [
      [
        { event: "comment", data: "keepalive" },
        { event: "status", data: JSON.stringify({ id: "ord-dup", status: "PREPARING", events: [1, 2, 3] }) },
      ],
      [
        // Rollover replays the exact same status and event count -> must be deduplicated.
        { event: "status", data: JSON.stringify({ id: "ord-dup", status: "PREPARING", events: [1, 2, 3] }) },
        { event: "status", data: JSON.stringify({ id: "ord-dup", status: "OUT_FOR_DELIVERY", events: [1, 2, 3, 4] }) },
      ],
      [
        { event: "status", data: JSON.stringify({ id: "ord-dup", status: "OUT_FOR_DELIVERY", events: [1, 2, 3, 4] }) },
        { event: "status", data: JSON.stringify({ id: "ord-dup", status: "DELIVERED", events: [1, 2, 3, 4, 5] }) },
      ],
    ];
    let idx = 0;
    const seen = [];
    const ac = new AbortController();

    await subscribeOrderEvents({
      orderId: "ord-dup",
      token: "jwt",
      initialStatus: "PLACED",
      signal: ac.signal,
      streamFn: async (_path, opts) => {
        for (const ev of slices[idx++] ?? []) {
          opts.onEvent(ev);
        }
      },
      sleepFn: async () => {},
      onStatus: (o) => seen.push(o.status),
    });

    assert.deepEqual(seen, ["PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]);
    assert.equal(idx, 3);
  });

  it("handles order switching without leaking callbacks or duplicate streams", async () => {
    let activeStreams = 0;
    let maxConcurrent = 0;
    const seenA = [];
    const seenB = [];
    const acA = new AbortController();
    const acB = new AbortController();

    const pA = subscribeOrderEvents({
      orderId: "ord-a",
      token: "jwt",
      initialStatus: "PLACED",
      signal: acA.signal,
      streamFn: async (_path, opts) => {
        activeStreams += 1;
        maxConcurrent = Math.max(maxConcurrent, activeStreams);
        try {
          opts.onEvent({
            event: "status",
            data: JSON.stringify({ id: "ord-a", status: "ACCEPTED" }),
          });
          // Simulate switching to order B while order A is still active.
          acA.abort();
          opts.onEvent({
            event: "status",
            data: JSON.stringify({ id: "ord-a", status: "DELIVERED" }),
          });
        } finally {
          activeStreams -= 1;
        }
      },
      sleepFn: async () => {},
      onStatus: (o) => seenA.push(o.status),
    });
    await pA;

    const pB = subscribeOrderEvents({
      orderId: "ord-b",
      token: "jwt",
      initialStatus: "PLACED",
      signal: acB.signal,
      streamFn: async (_path, opts) => {
        activeStreams += 1;
        maxConcurrent = Math.max(maxConcurrent, activeStreams);
        try {
          opts.onEvent({
            event: "status",
            data: JSON.stringify({ id: "ord-b", status: "DELIVERED" }),
          });
        } finally {
          activeStreams -= 1;
        }
      },
      sleepFn: async () => {},
      onStatus: (o) => seenB.push(o.status),
    });
    await pB;

    assert.equal(maxConcurrent, 1);
    assert.deepEqual(seenA, ["ACCEPTED"]);
    assert.deepEqual(seenB, ["DELIVERED"]);
  });

  it("handles 10 consecutive SSE rollover slices for long ETAs", async () => {
    const seen = [];
    let callIdx = 0;
    const ac = new AbortController();

    await subscribeOrderEvents({
      orderId: "ord-45m",
      token: "jwt",
      initialStatus: "PLACED",
      signal: ac.signal,
      streamFn: async (_path, opts) => {
        callIdx += 1;
        const status = callIdx < 10 ? "OUT_FOR_DELIVERY" : "DELIVERED";
        opts.onEvent({
          event: "status",
          data: JSON.stringify({ id: "ord-45m", status }),
        });
      },
      sleepFn: async () => {},
      onStatus: (o) => seen.push(o.status),
    });

    assert.equal(callIdx, 10);
    assert.deepEqual(seen, ["OUT_FOR_DELIVERY", "DELIVERED"]);
  });

  it("recovers from repeated transient disconnects with bounded backoff", async () => {
    let attempts = 0;
    const delays = [];
    const seen = [];
    const ac = new AbortController();

    await subscribeOrderEvents({
      orderId: "ord-flaky",
      token: "jwt",
      initialStatus: "PLACED",
      signal: ac.signal,
      baseRetryMs: 100,
      maxRetryMs: 400,
      streamFn: async (_path, opts) => {
        attempts += 1;
        if (attempts <= 4) {
          throw new Error("network dropped");
        }
        opts.onEvent({
          event: "status",
          data: JSON.stringify({ id: "ord-flaky", status: "CANCELLED" }),
        });
      },
      sleepFn: async (ms) => {
        delays.push(ms);
      },
      onStatus: (o) => seen.push(o.status),
    });

    assert.equal(attempts, 5);
    assert.deepEqual(delays, [100, 200, 400, 400]);
    assert.deepEqual(seen, ["CANCELLED"]);
    assert.equal(computeReconnectDelayMs(1, 1000, 15000), 1000);
    assert.equal(computeReconnectDelayMs(10, 1000, 15000), 15000);
  });

  it("stops immediately on fatal auth/not-found errors", async () => {
    let attempts = 0;
    let fatalCaught = false;
    const ac = new AbortController();

    await subscribeOrderEvents({
      orderId: "ord-404",
      token: "jwt",
      initialStatus: "PLACED",
      signal: ac.signal,
      streamFn: async () => {
        attempts += 1;
        throw { status: 404 };
      },
      isFatalError: (err) => typeof err === "object" && err !== null && err.status === 404,
      onFatalError: () => {
        fatalCaught = true;
      },
      onStatus: () => {},
    });

    assert.equal(attempts, 1);
    assert.equal(fatalCaught, true);
  });

  it("stops immediately when AbortSignal fires and does not open duplicate streams", async () => {
    const ac = new AbortController();
    let attempts = 0;
    let connected = null;

    await subscribeOrderEvents({
      orderId: "ord-abort",
      token: "jwt",
      initialStatus: "PLACED",
      signal: ac.signal,
      streamFn: async (_path, opts) => {
        attempts += 1;
        opts.onEvent({
          event: "status",
          data: JSON.stringify({ id: "ord-abort", status: "ACCEPTED" }),
        });
        ac.abort();
      },
      onStatus: () => {},
      onConnectionChange: (v) => {
        connected = v;
      },
    });

    assert.equal(attempts, 1);
    assert.equal(connected, false);
  });
});
