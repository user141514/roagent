# Phase 21 Task Outcome Surface Acceptance

Status: implementation complete, pending Checkpoint R acceptance

Date: 2026-10-07  
Branch: `feat/mission-control-bilingual-v2`  
Authority: `docs/MISSION_CONTROL_TASK_OUTCOME_V1_SPEC.md`

## Durable source

The Task outcome UI reads only existing durable Runtime Core projections:

- `TaskView.result`;
- `RuntimeCore.list_task_feedback(task_id)`.

No provider-private stream or browser-local execution result is introduced.

## Projection parity

Runtime Core feedback lookup now validates Task existence before querying
feedback rows.

This aligns feedback with other Task-owned nested resources:

- existing Task with no feedback -> empty list;
- missing Task -> `TaskNotFoundError`.

Read-only operator surfaces:

- CLI: `roagent task feedback --task-id <id>`;
- FastAPI: `GET /tasks/{task_id}/feedback`;
- generated OpenAPI/TypeScript client includes `TaskFeedbackView[]`.

Feedback order is the durable Runtime sequence order.

## Mission Control

The selected Task sheet now presents:

- **Task result / 任务结果** from `TaskView.result`;
- **Execution feedback / 过程反馈** from the feedback endpoint.

Feedback uses a separate selected-Task generation gate. A response initiated for
Task A is ignored if Task B becomes selected before it returns.

Result and feedback are presentation-only; lifecycle state continues to come
from authoritative Task snapshots.

## Real restart/browser acceptance

A disposable schema-v3 database was populated with a real Runtime Core
Supervisor execution using `FakeAgentAdapter`.

Task:

`task_1e107196a0be4e2d9e8214b98ebaf5c7`

Durable terminal state before serving:

- state: `succeeded`;
- result:
  - `summary = "vertical slice complete"`;
  - checks: runtime, feedback, persistence;
- feedback sequence 1:
  - message: `inspected runtime`;
  - payload: `{"step": 1}`;
- feedback sequence 2:
  - message: `verified persistence`;
  - payload: `{"step": 2}`.

The execution process was closed before the web Runtime was started, so the
browser consumed restart-reconstructed SQLite state rather than in-memory
Supervisor state.

Runtime served on `127.0.0.1:8015`.

API read-back returned the same SUCCEEDED Task result and both ordered feedback
rows.

A real Edge tab opened the production-built Mission Control, selected the Task,
and displayed:

- `Succeeded / 已完成`;
- Task result containing `vertical slice complete`;
- feedback Sequence 1: `inspected runtime` with `step: 1`;
- feedback Sequence 2: `verified persistence` with `step: 2`;
- `No active worktree binding`.

This demonstrates that the normal operator UI exposes durable execution outcome
without requiring Events/Inspector reconstruction.

## Scope

No Task lifecycle transition changed.
No feedback mutation API was added.
No execution transport changed.
No streaming/SSE/WebSocket path was introduced.
No provider-private raw transcript was exposed.
