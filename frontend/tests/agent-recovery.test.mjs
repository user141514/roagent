import assert from "node:assert/strict";
import test from "node:test";

import {
  createAgentInventoryRefreshCoordinator,
  executeAgentRecovery,
  planAgentRecovery,
} from "../src/agent-recovery.ts";

const agent = (agent_id, state) => ({ agent_id, state });

test("no recovery is needed for first-use or an already-active runtime", () => {
  assert.deepEqual(planAgentRecovery([]), { kind: "none" });
  assert.deepEqual(
    planAgentRecovery([
      agent("agent_active", "active"),
      agent("agent_created", "created"),
    ]),
    { kind: "none" },
  );
});

test("a created agent requires configure then activate", () => {
  assert.deepEqual(planAgentRecovery([agent("agent_one", "created")]), {
    kind: "existing",
    candidates: [
      {
        agentId: "agent_one",
        state: "created",
        steps: ["configure", "activate"],
      },
    ],
  });
});

test("a configured agent only requires activation", () => {
  assert.deepEqual(planAgentRecovery([agent("agent_one", "configured")]), {
    kind: "existing",
    candidates: [
      {
        agentId: "agent_one",
        state: "configured",
        steps: ["activate"],
      },
    ],
  });
});

test("multiple recoverable agents are returned for explicit operator selection", () => {
  assert.deepEqual(
    planAgentRecovery([
      agent("agent_a", "configured"),
      agent("agent_b", "created"),
      agent("agent_done", "finalized"),
    ]),
    {
      kind: "existing",
      candidates: [
        {
          agentId: "agent_a",
          state: "configured",
          steps: ["activate"],
        },
        {
          agentId: "agent_b",
          state: "created",
          steps: ["configure", "activate"],
        },
      ],
    },
  );
});

test("a runtime containing only finalized agents requires an explicit bootstrap", () => {
  assert.deepEqual(
    planAgentRecovery([
      agent("agent_old_a", "finalized"),
      agent("agent_old_b", "finalized"),
    ]),
    { kind: "bootstrap" },
  );
});

test("Agent refresh commits independently of unrelated inventory failure", async () => {
  const refreshAgents = createAgentInventoryRefreshCoordinator();
  let committed = [];
  let fresh = false;
  const unrelatedFailure = Promise.reject(new Error("goals unavailable")).catch(
    (error) => error.message,
  );

  const [_, unrelatedResult] = await Promise.all([
    refreshAgents(
      async () => [agent("agent_one", "configured")],
      (agents) => {
        committed = agents;
      },
      (value) => {
        fresh = value;
      },
    ),
    unrelatedFailure,
  ]);

  assert.deepEqual(committed, [agent("agent_one", "configured")]);
  assert.equal(fresh, true);
  assert.equal(unrelatedResult, "goals unavailable");
});

test("older Agent refresh cannot overwrite a newer authoritative response", async () => {
  const refreshAgents = createAgentInventoryRefreshCoordinator();
  let releaseOlder;
  let committed = [];
  let fresh = false;

  const older = refreshAgents(
    async () =>
      await new Promise((resolve) => {
        releaseOlder = () => resolve([agent("agent_one", "created")]);
      }),
    (agents) => {
      committed = agents;
    },
    (value) => {
      fresh = value;
    },
  );

  const newer = refreshAgents(
    async () => [agent("agent_one", "configured")],
    (agents) => {
      committed = agents;
    },
    (value) => {
      fresh = value;
    },
  );

  assert.equal(await newer, true);
  assert.deepEqual(committed, [agent("agent_one", "configured")]);
  assert.equal(fresh, true);

  releaseOlder();
  assert.equal(await older, false);
  assert.deepEqual(committed, [agent("agent_one", "configured")]);
  assert.equal(fresh, true);
});

test("partial failure does not settle until authoritative inventory refresh completes", async () => {
  const plan = planAgentRecovery([agent("agent_one", "created")]);
  const calls = [];
  let releaseRefresh;
  let refreshStarted = false;
  let settled = false;

  const attempt = executeAgentRecovery(plan, "", {
    createAgent: async () => {
      throw new Error("unexpected create");
    },
    configureAgent: async (agentId) => {
      calls.push(`configure:${agentId}`);
    },
    activateAgent: async (agentId) => {
      calls.push(`activate:${agentId}`);
      throw new Error("activate failed");
    },
    refreshAgents: async () => {
      calls.push("refresh");
      refreshStarted = true;
      await new Promise((resolve) => {
        releaseRefresh = resolve;
      });
    },
  }).then(
    (value) => {
      settled = true;
      return value;
    },
    (error) => {
      settled = true;
      throw error;
    },
  );

  for (let index = 0; index < 20 && !refreshStarted; index += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }

  assert.equal(refreshStarted, true);
  assert.equal(settled, false);
  assert.deepEqual(calls, [
    "configure:agent_one",
    "activate:agent_one",
    "refresh",
  ]);

  releaseRefresh();
  await assert.rejects(attempt, /activate failed/);
  assert.equal(settled, true);
});
