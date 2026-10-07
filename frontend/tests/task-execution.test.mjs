import assert from "node:assert/strict";
import test from "node:test";

import {
  TaskObservationTimeoutError,
  createSelectedTaskDetailGate,
  createTaskOperationLock,
  createTaskSnapshotCoordinator,
  monitorTaskProjection,
  observeTaskRun,
  shouldSurfaceRunRequestError,
} from "../src/task-execution.ts";

const deferred = () => {
  let resolve;
  let reject;
  const promise = new Promise((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
};

test("run transport error stays visible for authoritative RUNNING unknown state", () => {
  assert.equal(shouldSurfaceRunRequestError("running", new Error("timeout")), true);
  assert.equal(shouldSurfaceRunRequestError("pending", new Error("timeout")), true);
  assert.equal(shouldSurfaceRunRequestError("failed", new Error("provider failed")), false);
  assert.equal(shouldSurfaceRunRequestError("cancelled", new Error("terminated")), false);
  assert.equal(shouldSurfaceRunRequestError("cancelling", new Error("terminated")), false);
  assert.equal(shouldSurfaceRunRequestError("succeeded", new Error("transport")), false);
  assert.equal(shouldSurfaceRunRequestError("running", null), false);
});

test("operation lock rejects a duplicate before any async boundary", () => {
  const lock = createTaskOperationLock();

  assert.equal(lock.acquire("task_one"), true);
  assert.equal(lock.acquire("task_one"), false);
  assert.deepEqual(lock.snapshot(), ["task_one"]);

  lock.release("task_one");
  assert.equal(lock.acquire("task_one"), true);
});

test("older Task observation cannot overwrite a newer cancellation snapshot", async () => {
  const coordinator = createTaskSnapshotCoordinator();
  const oldResponse = deferred();
  const commits = [];

  const oldObservation = coordinator.observe(
    "task_one",
    async () => await oldResponse.promise,
    (task) => commits.push(task.state),
  );

  coordinator.commitAuthoritative(
    { task_id: "task_one", state: "cancelled" },
    (task) => commits.push(task.state),
  );

  oldResponse.resolve({ task_id: "task_one", state: "running" });
  const result = await oldObservation;

  assert.equal(result.committed, false);
  assert.deepEqual(commits, ["cancelled"]);
});

test("older Task inventory cannot overwrite a newer cancellation snapshot", () => {
  const coordinator = createTaskSnapshotCoordinator();
  const inventoryTicket = coordinator.beginInventory();
  const current = [{ task_id: "task_one", state: "running" }];

  coordinator.commitAuthoritative(
    { task_id: "task_one", state: "cancelled" },
    (task) => {
      current[0] = task;
    },
  );

  const merged = coordinator.mergeInventory(
    inventoryTicket,
    [{ task_id: "task_one", state: "running" }],
    current,
  );

  assert.deepEqual(merged, [{ task_id: "task_one", state: "cancelled" }]);
});

test("worktree response is rejected after selected Task changes", () => {
  const gate = createSelectedTaskDetailGate();
  const taskATicket = gate.begin("task_a");

  gate.invalidate();

  assert.equal(gate.canCommit(taskATicket, "task_b"), false);

  const taskBTicket = gate.begin("task_b");
  assert.equal(gate.canCommit(taskBTicket, "task_b"), true);
});

test("evidence response is rejected after selected Task changes", () => {
  const evidenceGate = createSelectedTaskDetailGate();
  const taskATicket = evidenceGate.begin("task_a");

  evidenceGate.invalidate();

  assert.equal(evidenceGate.canCommit(taskATicket, "task_b"), false);

  const taskBTicket = evidenceGate.begin("task_b");
  assert.equal(evidenceGate.canCommit(taskBTicket, "task_b"), true);
});

test("selected Task monitor converges external lifecycle to terminal state", async () => {
  const snapshots = [
    { task_id: "task_one", state: "pending" },
    { task_id: "task_one", state: "running" },
    { task_id: "task_one", state: "succeeded" },
  ];
  const commits = [];
  const terminal = [];

  await monitorTaskProjection({
    fetchTask: async () => snapshots.shift(),
    onSnapshot: (task) => commits.push(task.state),
    onTerminal: async (task) => terminal.push(task.state),
    shouldContinue: () => true,
    wait: async () => {},
    pollIntervalMs: 0,
    observationTimeoutMs: 50,
  });

  assert.deepEqual(commits, ["pending", "running", "succeeded"]);
  assert.deepEqual(terminal, ["succeeded"]);
});

test("selected Task monitor retries after transient observation failure", async () => {
  let calls = 0;
  const commits = [];
  const errors = [];

  await monitorTaskProjection({
    fetchTask: async () => {
      calls += 1;
      if (calls === 1) {
        throw new Error("temporary read failure");
      }
      return { task_id: "task_one", state: "cancelled" };
    },
    onSnapshot: (task) => commits.push(task.state),
    onTerminal: async () => {},
    onObservationError: (error) => errors.push(error.message),
    shouldContinue: () => true,
    wait: async () => {},
    pollIntervalMs: 0,
    observationTimeoutMs: 50,
  });

  assert.equal(calls, 2);
  assert.deepEqual(commits, ["cancelled"]);
  assert.deepEqual(errors, ["temporary read failure"]);
});

test("selected Task monitor stops without committing after selection changes", async () => {
  const response = deferred();
  const commits = [];
  let current = true;

  const attempt = monitorTaskProjection({
    fetchTask: async () => await response.promise,
    onSnapshot: (task) => commits.push(task.state),
    onTerminal: async () => {},
    shouldContinue: () => current,
    wait: async () => {},
    pollIntervalMs: 0,
    observationTimeoutMs: 1000,
  });

  await new Promise((resolve) => setImmediate(resolve));
  current = false;
  response.resolve({ task_id: "task_one", state: "running" });
  await attempt;

  assert.deepEqual(commits, []);
});

test("selected Task monitor fences the coordinator commit after effect cleanup", async () => {
  const coordinator = createTaskSnapshotCoordinator();
  const response = deferred();
  const commits = [];
  let current = true;

  const attempt = monitorTaskProjection({
    fetchTask: async () => {
      const observed = await coordinator.observe(
        "task_one",
        async () => await response.promise,
        (task) => commits.push(task.state),
        () => current,
      );
      return observed.task;
    },
    onSnapshot: () => {},
    onTerminal: async () => {},
    shouldContinue: () => current,
    wait: async () => {},
    pollIntervalMs: 0,
    observationTimeoutMs: 1000,
  });

  await new Promise((resolve) => setImmediate(resolve));
  current = false;
  response.resolve({ task_id: "task_one", state: "running" });
  await attempt;

  assert.deepEqual(commits, []);
});

test("RUNNING becomes observable before the long run request settles", async () => {
  const run = deferred();
  const commits = [];
  const snapshots = [
    { task_id: "task_one", state: "pending" },
    { task_id: "task_one", state: "running" },
    { task_id: "task_one", state: "succeeded" },
  ];
  let settled = false;

  const attempt = observeTaskRun({
    startRun: async () => await run.promise,
    fetchTask: async () => snapshots.shift(),
    commitTask: (task) => commits.push(task.state),
    wait: async () => {},
    pollIntervalMs: 0,
  }).then((result) => {
    settled = true;
    return result;
  });

  for (let index = 0; index < 20 && !commits.includes("running"); index += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }

  assert.deepEqual(commits, ["pending", "running"]);
  assert.equal(settled, false);

  run.resolve();
  const result = await attempt;

  assert.equal(result.requestError, null);
  assert.equal(result.task.state, "succeeded");
  assert.deepEqual(commits, ["pending", "running", "succeeded"]);
});

test("hung startup observation is preempted when the run request settles", async () => {
  const run = deferred();
  const never = new Promise(() => {});
  let fetchCount = 0;

  const attempt = observeTaskRun({
    startRun: async () => await run.promise,
    fetchTask: async () => {
      fetchCount += 1;
      if (fetchCount === 1) {
        return await never;
      }
      return { task_id: "task_one", state: "succeeded" };
    },
    commitTask: () => {},
    pollIntervalMs: 0,
    observationTimeoutMs: 1000,
  });

  for (let index = 0; index < 20 && fetchCount === 0; index += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
  assert.equal(fetchCount, 1);

  run.resolve();
  const result = await Promise.race([
    attempt,
    new Promise((_, reject) =>
      setTimeout(() => reject(new Error("observer remained hung")), 100),
    ),
  ]);

  assert.equal(result.task.state, "succeeded");
  assert.equal(fetchCount, 2);
});

test("hung final authoritative read is bounded", async () => {
  await assert.rejects(
    observeTaskRun({
      startRun: async () => {},
      fetchTask: async () => await new Promise(() => {}),
      commitTask: () => {},
      maxStartupPolls: 0,
      observationTimeoutMs: 5,
    }),
    TaskObservationTimeoutError,
  );
});

test("authoritative CANCELLED state wins over a run-request error", async () => {
  const commits = [];
  const snapshots = [
    { task_id: "task_one", state: "running" },
    { task_id: "task_one", state: "cancelled" },
  ];

  const result = await observeTaskRun({
    startRun: async () => {
      throw new Error("provider process terminated");
    },
    fetchTask: async () => snapshots.shift(),
    commitTask: (task) => commits.push(task.state),
    wait: async () => {},
    pollIntervalMs: 0,
  });

  assert.match(result.requestError.message, /terminated/);
  assert.equal(result.task.state, "cancelled");
  assert.deepEqual(commits, ["running", "cancelled"]);
});
