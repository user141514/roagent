# Mission Control Durable Task Evidence — Phase 22

Status: implementation slice

## Problem

RoAgent already binds every accepted terminal Task transition to one durable
`evidence_observation_id`.

Before this slice, normal operator surfaces exposed only that opaque id. A user
could see that a Task was FAILED, CANCELLED or SUCCEEDED, but understanding the
accepted evidence required dropping into raw Events/Inspector internals.

The most visible symptom was a proven failed execution whose durable state was
correctly FAILED while Mission Control still surfaced the transport-level text
`Internal Server Error` as the primary explanation.

## Authority boundary

This slice is read-only.

Runtime Core remains the sole authority for:

- Task lifecycle;
- which observation is accepted as terminal evidence;
- Task/evidence incarnation binding;
- evidence payload persistence.

Mission Control never infers lifecycle from evidence. Task state still comes
only from `TaskView.state`.

No generic observation-list surface is added.

## Runtime projection

`RuntimeCore.get_task_evidence(task_id)`:

1. validates that the Task exists;
2. returns `None` when the Task has no bound terminal evidence;
3. loads exactly `Task.evidence_observation_id`;
4. verifies that observation `subject_id` equals the Task id;
5. verifies that observation `incarnation_id` equals the Task incarnation;
6. raises `RuntimeInvariantError` rather than silently showing mismatched
   durable data.

The projection does not search Events or infer evidence from Task state.

## Operator surfaces

### CLI

`roagent task evidence --task-id <id>`

returns the Task-bound durable Observation or JSON `null`.

### FastAPI

`GET /tasks/{task_id}/evidence`

returns `TaskEvidenceView | null`.

Missing Task uses the existing error mapping and returns 404
`TaskNotFoundError`.

The route is generated into OpenAPI and the TypeScript client.

### Mission Control

The selected Task sheet gains a **Terminal evidence / 终态证据** card.

It displays only the Task-bound evidence projection:

- observation kind;
- source;
- observed time;
- durable normalized value.

Known accepted evidence kinds receive concise human explanations:

- `adapter.result`;
- `adapter.cancelled`;
- `adapter.lost`;
- `adapter.start_rejected`;
- `operator.external_effect_quiescent`.

Unknown future kinds remain representable by kind name plus durable value.

The evidence request uses its own selected-Task generation gate so a late Task A
response cannot populate Task B.

## Failed Run presentation

If the long `POST /run` request ends with a transport/provider error but the
final authoritative Task reread is FAILED, Mission Control treats FAILED as the
lifecycle conclusion and surfaces the durable evidence card.

A transport-level `Internal Server Error` must not override the accepted FAILED
projection.

This does not hide ambiguity: if the final authoritative Task is not FAILED (for
example UNKNOWN/RUNNING after timeout), the request error remains visible.

## Data exposure boundary

Only the already accepted terminal observation is exposed.

The slice does not add:

- observation listing/search;
- provider-private transcript browsing;
- stdout/stderr streaming;
- internal process ids;
- arbitrary reported observations.

Evidence payload stays whatever Runtime Core already accepted for the terminal
transition.

## Acceptance

- pending Task evidence projection returns null;
- missing Task raises `TaskNotFoundError`;
- terminal Task returns the exact accepted observation;
- Task/evidence subject and incarnation mismatch fail as Runtime invariant;
- CLI/API/OpenAPI/generated client expose the read-only projection;
- Mission Control evidence request is selection-safe;
- known evidence kinds render an explanation plus strict durable fields;
- FAILED authoritative state suppresses generic transport failure as the primary
  conclusion;
- real browser acceptance shows a failed Task with durable failure evidence and
  no misleading Internal Server Error banner;
- full gates and independent OMP audit are green.

## Explicitly deferred

- generic observation browser;
- evidence mutation;
- failure retry policy;
- raw provider logs/transcripts;
- SSE/WebSocket evidence push;
- provider-specific diagnostic schema;
- lifecycle inference from evidence.
