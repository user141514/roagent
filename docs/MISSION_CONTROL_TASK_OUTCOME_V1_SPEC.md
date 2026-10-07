# Mission Control Task Outcome Surface — Phase 21

Status: implementation slice

## Problem

RoAgent already persists two operator-relevant execution outputs:

- `ActionTask.result`, accepted by Runtime Core only from trusted
  `adapter.result` evidence;
- ordered `TaskFeedback` rows recorded during execution.

Before this slice, the supported operator surfaces exposed Task lifecycle state,
incarnation, evidence id and artifacts, but did not expose Task feedback through
CLI/FastAPI and did not present result/feedback as first-class Mission Control
content.

A user therefore had to inspect raw events or the diagnostic Inspector to
reconstruct what an execution actually produced.

## Authority boundary

This slice is read-only.

Runtime Core remains the sole authority for:

- Task lifecycle;
- Task result;
- feedback persistence and ordering;
- evidence binding.

Mission Control, CLI and FastAPI only read the durable projections.

Feedback and result must never be interpreted as lifecycle truth.

No provider stdout/stderr stream, private provider ids, or live transport state
is introduced.

## Runtime projection

`RuntimeCore.list_task_feedback(task_id)` first validates that the Task exists,
matching other Task-owned nested resources such as artifacts.

Therefore:

- existing Task with no feedback -> `[]`;
- missing Task -> `TaskNotFoundError`.

Feedback remains ordered by durable `sequence`.

## Operator surfaces

### CLI

`roagent task feedback --task-id <id>`

returns the durable ordered feedback projection.

### FastAPI

`GET /tasks/{task_id}/feedback`

returns `TaskFeedbackView[]`.

Missing Task uses the existing Runtime error mapping and returns 404 with
`TaskNotFoundError`.

The route is included in OpenAPI and the generated TypeScript client.

### Mission Control

The selected Task sheet gains two outcome panels:

1. **Task result**
   - reads only `TaskView.result`;
   - displays the durable normalized JSON result;
   - explicitly shows an empty state when no result exists.

2. **Execution feedback**
   - reads only `GET /tasks/{task_id}/feedback`;
   - preserves sequence ordering;
   - shows message plus normalized payload;
   - uses an independent selection-generation gate so a late Task A feedback
     response cannot populate Task B.

Feedback is reread when a Task is selected and after relevant execution or
reconciliation completion.

## Acceptance

- missing Task feedback query raises `TaskNotFoundError` in Runtime Core;
- CLI returns ordered durable feedback;
- FastAPI returns ordered feedback and missing Task 404;
- OpenAPI/generated client contain the read-only feedback route;
- Mission Control displays durable Task result without duplicating lifecycle
  state;
- Mission Control displays ordered feedback and payloads;
- stale feedback response cannot cross Task selection;
- real browser acceptance uses a restarted Runtime containing a SUCCEEDED Task
  with persisted result and two feedback records;
- browser directly shows result, both feedback messages/payloads, SUCCEEDED
  state and no active worktree binding;
- full gates and independent OMP audit are green.

## Explicitly deferred

- streaming stdout/stderr;
- SSE/WebSocket feedback push;
- provider-private transcript exposure;
- feedback mutation/edit/delete;
- feedback-based Task state inference;
- generalized logs/telemetry UI.
