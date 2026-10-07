import assert from "node:assert/strict";
import test from "node:test";

import {
  monitorRuntimeHealth,
  runtimeHealthState,
} from "../src/runtime-health.ts";

test("health presentation distinguishes checking from unavailable", () => {
  assert.equal(runtimeHealthState(null), "checking");
  assert.equal(runtimeHealthState({ status: "loading" }), "checking");
  assert.equal(runtimeHealthState({ ready: false }), "unavailable");
  assert.equal(runtimeHealthState({ ready: true, schema_version: 3 }), "ready");
});

test("health monitor converges ready to unavailable and back to ready", async () => {
  const sequence = [
    { kind: "ready", value: { ready: true, schema_version: 3 } },
    { kind: "error", value: new Error("connection refused") },
    { kind: "ready", value: { ready: true, schema_version: 3 } },
  ];
  const states = [];

  await monitorRuntimeHealth({
    fetchHealth: async () => {
      const next = sequence.shift();
      if (next.kind === "error") {
        throw next.value;
      }
      return next.value;
    },
    onReady: (health) => states.push(["ready", health.schema_version]),
    onUnavailable: (error) => states.push(["down", error.message]),
    shouldContinue: () => states.length < 3,
    wait: async () => {},
    pollIntervalMs: 0,
    requestTimeoutMs: 50,
  });

  assert.deepEqual(states, [
    ["ready", 3],
    ["down", "connection refused"],
    ["ready", 3],
  ]);
});

test("health monitor aborts a hung request at its timeout", async () => {
  let signalSeen = null;
  const errors = [];

  await monitorRuntimeHealth({
    fetchHealth: async (signal) => {
      signalSeen = signal;
      return await new Promise((_, reject) => {
        signal.addEventListener(
          "abort",
          () => reject(new Error("aborted health request")),
          { once: true },
        );
      });
    },
    onReady: () => {
      throw new Error("unexpected ready");
    },
    onUnavailable: (error) => errors.push(error.name),
    shouldContinue: () => errors.length === 0,
    wait: async () => {},
    pollIntervalMs: 0,
    requestTimeoutMs: 5,
  });

  assert.equal(signalSeen.aborted, true);
  assert.deepEqual(errors, ["RuntimeHealthTimeoutError"]);
});

test("health monitor does not commit a response after cleanup", async () => {
  let resolveHealth;
  let active = true;
  const states = [];

  const attempt = monitorRuntimeHealth({
    fetchHealth: async () =>
      await new Promise((resolve) => {
        resolveHealth = resolve;
      }),
    onReady: () => states.push("ready"),
    onUnavailable: () => states.push("down"),
    shouldContinue: () => active,
    wait: async () => {},
    pollIntervalMs: 0,
    requestTimeoutMs: 1000,
  });

  await new Promise((resolve) => setImmediate(resolve));
  active = false;
  resolveHealth({ ready: true, schema_version: 3 });
  await attempt;

  assert.deepEqual(states, []);
});
