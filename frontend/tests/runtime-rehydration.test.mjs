import assert from "node:assert/strict";
import test from "node:test";

import {
  createRuntimeInventoryRefreshCoordinator,
  refreshRuntimeProjectionOnce,
  rehydrateRuntimeInventory,
  rehydrateSelectedRuntimeProjection,
} from "../src/runtime-rehydration.ts";

test("older reconnect inventory batch cannot commit after a newer batch starts", () => {
  const coordinator = createRuntimeInventoryRefreshCoordinator();
  const older = coordinator.begin();
  const newer = coordinator.begin();

  assert.equal(coordinator.canCommit(older), false);
  assert.equal(coordinator.canCommit(newer), true);
});

test("reconnect inventory batch is fenced after cleanup", () => {
  const coordinator = createRuntimeInventoryRefreshCoordinator();
  const ticket = coordinator.begin();
  let active = true;

  assert.equal(coordinator.canCommit(ticket, () => active), true);
  active = false;
  assert.equal(coordinator.canCommit(ticket, () => active), false);
});

test("selected reconnect projection does not refresh an old selection", async () => {
  let current = { kind: "goal", id: "goal_a" };
  const calls = [];

  current = { kind: "goal", id: "goal_b" };
  const refreshed = await rehydrateSelectedRuntimeProjection({
    capturedSelection: { kind: "goal", id: "goal_a" },
    currentSelection: () => current,
    refresh: async (selection) => {
      calls.push(selection);
      return true;
    },
    shouldContinue: () => true,
  });

  assert.equal(refreshed, false);
  assert.deepEqual(calls, []);
});

test("selected reconnect projection fences a detail commit after selection changes", async () => {
  let current = { kind: "goal", id: "goal_a" };
  let allowCommit = null;

  const attempt = rehydrateSelectedRuntimeProjection({
    capturedSelection: { kind: "goal", id: "goal_a" },
    currentSelection: () => current,
    refresh: async (_selection, shouldCommit) => {
      allowCommit = shouldCommit;
      await new Promise((resolve) => setImmediate(resolve));
      return shouldCommit();
    },
    shouldContinue: () => true,
  });

  current = { kind: "goal", id: "goal_b" };

  assert.equal(await attempt, false);
  assert.equal(allowCommit(), false);
});

test("manual Runtime refresh stops when inventory refresh fails", async () => {
  let detailCalls = 0;

  const refreshed = await refreshRuntimeProjectionOnce({
    refreshInventory: async () => false,
    refreshSelected: async () => {
      detailCalls += 1;
    },
    shouldContinue: () => true,
  });

  assert.equal(refreshed, false);
  assert.equal(detailCalls, 0);
});

test("manual Runtime refresh fences selected detail after cleanup", async () => {
  let active = true;
  let detailCalls = 0;

  const refreshed = await refreshRuntimeProjectionOnce({
    refreshInventory: async () => {
      active = false;
      return true;
    },
    refreshSelected: async () => {
      detailCalls += 1;
    },
    shouldContinue: () => active,
  });

  assert.equal(refreshed, false);
  assert.equal(detailCalls, 0);
});

test("manual Runtime refresh updates inventory then current detail once", async () => {
  const calls = [];

  const refreshed = await refreshRuntimeProjectionOnce({
    refreshInventory: async () => {
      calls.push("inventory");
      return true;
    },
    refreshSelected: async () => {
      calls.push("detail");
    },
    shouldContinue: () => true,
  });

  assert.equal(refreshed, true);
  assert.deepEqual(calls, ["inventory", "detail"]);
});

test("Runtime inventory rehydration retries a transient failure then succeeds", async () => {
  const attempts = [];
  const waits = [];

  const success = await rehydrateRuntimeInventory({
    refresh: async () => {
      attempts.push(attempts.length + 1);
      return attempts.length >= 2;
    },
    shouldContinue: () => true,
    wait: async (milliseconds) => {
      waits.push(milliseconds);
    },
    retryDelayMs: 25,
    maxAttempts: 3,
  });

  assert.equal(success, true);
  assert.deepEqual(attempts, [1, 2]);
  assert.deepEqual(waits, [25]);
});

test("Runtime inventory rehydration stops after cleanup before retry", async () => {
  let active = true;
  let attempts = 0;

  const success = await rehydrateRuntimeInventory({
    refresh: async () => {
      attempts += 1;
      active = false;
      return false;
    },
    shouldContinue: () => active,
    wait: async () => {
      throw new Error("wait should not run after cleanup");
    },
    retryDelayMs: 25,
    maxAttempts: 3,
  });

  assert.equal(success, false);
  assert.equal(attempts, 1);
});

test("Runtime inventory rehydration remains bounded after repeated failures", async () => {
  let attempts = 0;

  const success = await rehydrateRuntimeInventory({
    refresh: async () => {
      attempts += 1;
      return false;
    },
    shouldContinue: () => true,
    wait: async () => {},
    retryDelayMs: 0,
    maxAttempts: 3,
  });

  assert.equal(success, false);
  assert.equal(attempts, 3);
});
