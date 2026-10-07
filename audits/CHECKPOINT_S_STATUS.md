# Checkpoint S Status — Durable Task Evidence Explanation

Status: **PASS / ON_PLAN**

Date: 2026-10-07  
Branch: `feat/mission-control-bilingual-v2`  
Authority: `docs/MISSION_CONTROL_TASK_EVIDENCE_V1_SPEC.md`

## Independent review

Checkpoint S was executed as an independent **read-only OMP** audit through
Orca. The reviewer inspected the actual Phase 22 diff, untracked specification,
acceptance evidence, Runtime projection, CLI/API surfaces, generated
OpenAPI/TypeScript client, Mission Control task/evidence flow, and focused tests.

Final verdict:

> **PASS / ON_PLAN**

No correctness blocker remains.

## Accepted authority boundaries

- Runtime Core remains the sole Task lifecycle authority.
- `RuntimeCore.get_task_evidence(task_id)` is read-only and loads only the
  observation id already bound by the authoritative Task projection.
- A Task without bound evidence returns `None`.
- A missing Task raises `TaskNotFoundError`.
- Wrong-task or wrong-incarnation durable evidence raises
  `RuntimeInvariantError`; it is never silently displayed.
- Mission Control still renders lifecycle only from `TaskView.state`.
- Evidence explanation never drives a lifecycle transition or retry.
- The evidence API is Task-scoped; no generic observation list/search endpoint
  was added.
- CLI/API/OpenAPI/generated client remain read-only and schema-consistent.

## Selection and presentation safety

The evidence request has its own selected-Task generation gate.

A late Task A evidence response therefore cannot populate Task B.

Known evidence kinds receive bounded bilingual explanations while preserving
the durable fields for inspection:

- kind,
- source,
- observed time,
- normalized value.

Unknown future kinds remain displayable by their durable kind/value without
becoming lifecycle truth.

## Run-error boundary

The reviewer confirmed the intended distinction:

- authoritative FAILED state wins over a generic long-Run transport error and
  the durable accepted evidence becomes the primary explanation;
- PENDING/RUNNING UNKNOWN outcomes continue to surface the request/transport
  error rather than being falsely normalized into failure.

This preserves the conservative UNKNOWN boundary.

## Data exposure boundary

The Phase 22 surface does not expose:

- arbitrary reported or inferred observations,
- generic observation browsing,
- provider-private thread/type ids,
- process ids,
- raw stdout/stderr transcripts,
- streaming/SSE/WebSocket state.

Only the Task-bound accepted terminal observation is projected.

## Real browser/restart evidence

The production-built Mission Control was exercised against a disposable Runtime
whose adapter raised:

`AdapterStartRejected("phase22 synthetic preflight rejection")`

The browser Run action produced authoritative FAILED state with durable
`adapter.start_rejected` evidence, displayed the rejection reason in both
languages, removed the active worktree binding, and did not leave
`Internal Server Error` as the primary Task conclusion.

A fresh Runtime then reopened the same SQLite database and reconstructed the
same FAILED state, incarnation, evidence id, explanation, evidence value, and
released-worktree state.

## Final gates

- `npm --prefix frontend test` — **18 passed**
- `npm --prefix frontend run typecheck` — PASS
- `npm --prefix frontend run build` — PASS
- `uv run pytest -q` — **205 passed**
- `uv run ruff check .` — PASS
- `git diff --check` — PASS
- generated runtime client check — PASS

Only the pre-existing Starlette/httpx deprecation warning remains.

## Acceptance

Checkpoint S is accepted as **PASS / ON_PLAN**.

Phase 22 — Durable Task evidence explanation is complete.
