import assert from "node:assert/strict";
import test from "node:test";

import { projectObservation, observationGroups } from "../src/observation-projection.ts";

const coreEvent = {
  event_id: "evt-1", event_type: "task_provisioned",
  aggregate_type: "task", aggregate_id: "task-1",
  command_id: "cmd-1", causation_id: null, correlation_id: null,
  occurred_at: "2026-10-16T08:00:00Z", payload: { note: "secret-must-not-leak" },
};
const chatEvent = {
  seq: 7, conversation_id: "conv-1", turn_id: "turn-1",
  kind: "completed", text: "private-output",
  created_at: "2026-10-16T08:01:00Z",
};
const chatTurn = {
  id: "turn-1", conversation_id: "conv-1", request_id: "req-1",
  text: "do private work", reply: "private answer", status: "completed",
  error_code: null, created_at: "2026-10-16T08:00:10Z",
  updated_at: "2026-10-16T08:01:00Z",
};
const handoff = {
  id: "hand-1", worktree: "E:/roagent", request_id: "hreq-1",
  source_conversation_id: "conv-1", task_text: "private work",
  status: "reviewed", terminal_id: "terminal-1",
  previous_terminal_id: null, terminal_lost_at: null,
  review_note: "private review", output_sha256: "hash",
  created_at: "2026-10-16T08:01:20Z",
  updated_at: "2026-10-16T08:02:00Z",
};
const terminal = {
  terminal_id: "terminal-1", worktree: "E:/roagent", title: "PowerShell",
  preset: "powershell", created_at: "2026-10-16T08:01:24Z",
  running: true, process_id: 1234,
};

test("empty observation is truly empty, not a fabricated execution", () => {
  const result = projectObservation({
    runtimeEvents: [], chatEvents: [], chatTurns: [],
    handoffs: [], terminals: [],
  });
  assert.deepEqual(result, []);
  assert.deepEqual(observationGroups(result), []);
});

test("project Core and Chat event evidence without copying private messages or payloads", () => {
  const result = projectObservation({
    runtimeEvents: [coreEvent], chatEvents: [chatEvent],
    chatTurns: [chatTurn], handoffs: [], terminals: [],
  });
  const runtime = result.find(item => item.id === "runtime:evt-1");
  const chat = result.find(item => item.id === "chat:conv-1:7");
  assert.equal(runtime?.proof, "event");
  assert.equal(runtime?.objectId, "task-1");
  assert.equal(runtime?.source, "runtime");
  assert.equal(chat?.proof, "event");
  assert.equal(chat?.objectId, "conv-1");
  assert.ok(result.find(item => item.id === "chat-state:turn-1"));
  assert.equal(JSON.stringify(result).includes("private"), false);
  assert.equal(JSON.stringify(result).includes("secret"), false);
  assert.equal(result[0].id, "chat-state:turn-1"); // stable timestamps use a deterministic tiebreak
});

test("Work handoffs and terminal sessions are marked as state snapshots, not Runtime events", () => {
  const result = projectObservation({
    runtimeEvents: [], chatEvents: [], chatTurns: [],
    handoffs: [handoff], terminals: [terminal],
  });
  assert.equal(result.length, 2);
  const work = result.find(item => item.id === "work:hand-1");
  const term = result.find(item => item.id === "terminal:terminal-1");
  assert.equal(work?.proof, "snapshot");
  assert.equal(work?.linkedConversationId, "conv-1");
  assert.equal(work?.status, "reviewed");
  assert.equal(work?.outputDigest, "hash");
  assert.equal(term?.proof, "snapshot");
  assert.match(term?.title || "", /终端/);
  assert.equal(result.some(item => /任务完成/.test(item.title)), false);
});

test("graph groups only explicitly equal owner keys and retains source separation", () => {
  const first = { ...coreEvent };
  const second = { ...coreEvent, event_id: "evt-2", event_type: "task_running",
    occurred_at: "2026-10-16T08:02:30Z" };
  const other = { ...coreEvent, event_id: "evt-3", aggregate_id: "task-2",
    occurred_at: "2026-10-16T08:03:00Z" };
  const result = projectObservation({
    runtimeEvents: [first, second, other], chatEvents: [chatEvent],
    chatTurns: [], handoffs: [handoff], terminals: [],
  });
  const groups = observationGroups(result);
  const runtime = groups.find(group => group.source === "runtime");
  assert.equal(runtime?.chains.length, 2);
  assert.deepEqual(runtime?.chains.find(chain => chain.objectId === "task-1")?.nodes.map(x=>x.id),
    ["runtime:evt-1","runtime:evt-2"]);
  assert.equal(groups.find(group => group.source === "work")?.chains[0].nodes[0].proof, "snapshot");
  assert.equal(groups.find(group => group.source === "chat")?.chains[0].source, "chat");
});
