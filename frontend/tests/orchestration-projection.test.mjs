import assert from "node:assert/strict";
import test from "node:test";

import {
  projectWorktreeRows,
  summarizeWorkbench,
} from "../src/orchestration-projection.ts";

test("worktrees preserve Runtime identity and do not infer claims", () => {
  const worktrees = [
    {
      resource_id: "resource:1",
      locator: "E:\\projects\\research",
      active_task_id: "task:1",
      last_used_at: "2026-10-12T00:00:00Z",
    },
    {
      resource_id: "resource:2",
      locator: "E:/projects/project-b/",
      active_task_id: null,
      last_used_at: "2026-10-11T00:00:00Z",
    },
  ];
  const tasks = [
    { task_id: "task:1", title: "Analyze source", state: "running", agent_id: "a1" },
  ];
  const rows = projectWorktreeRows(worktrees, tasks);
  assert.deepEqual(
    rows.map((row) => [row.resourceId, row.displayName, row.available]),
    [
      ["resource:1", "research", false],
      ["resource:2", "project-b", true],
    ],
  );
  assert.equal(rows[0].ownerTask?.title, "Analyze source");
  assert.equal(rows[0].ownerTaskId, "task:1");
  assert.equal(rows[1].ownerTask, null);
  assert.equal(worktrees[0].active_task_id, "task:1");
});

test("stale Task inventory does not make an existing claim disappear", () => {
  const worktrees = [{
    resource_id: "r", locator: "E:/repo", active_task_id: "unknown-task",
    last_used_at: "2026-10-12T00:00:00Z",
  }];
  const rows = projectWorktreeRows(worktrees, []);
  assert.equal(rows[0].available, false);
  assert.equal(rows[0].ownerTask, null);
  assert.equal(rows[0].ownerTaskId, "unknown-task");
});

test("workbench summary is a presentation projection only", () => {
  const worktrees = [
    { resource_id: "one", locator: "E:/a", active_task_id: "task1", last_used_at: "" },
    { resource_id: "two", locator: "E:/b", active_task_id: null, last_used_at: "" },
  ];
  const agents = [
    { agent_id: "a", name: "Agent A", state: "active" },
    { agent_id: "b", name: "Agent B", state: "configured" },
  ];
  const tasks = [
    { task_id: "task1", title: "Running", agent_id: "a", state: "running" },
    { task_id: "task2", title: "Pending", agent_id: "a", state: "pending" },
  ];
  assert.deepEqual(summarizeWorkbench(worktrees, agents, tasks), {
    rememberedWorktrees: 2,
    availableWorktrees: 1,
    claimedWorktrees: 1,
    activeAgents: 1,
    runningTasks: 1,
  });
});
