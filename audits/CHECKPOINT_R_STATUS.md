# Checkpoint R Status — Durable Task Outcome Surface

Status: **PASS / ON_PLAN**

Date: 2026-10-07  
Branch: `feat/mission-control-bilingual-v2`  
Authority: `docs/MISSION_CONTROL_TASK_OUTCOME_V1_SPEC.md`

## Independent review

Checkpoint R was executed as an independent **read-only OMP** review through
Orca. The reviewer inspected the actual tracked diff, untracked Phase 21 files,
Runtime projection, CLI/API surfaces, generated OpenAPI/TypeScript client,
Mission Control selection gates, tests, and restart/browser evidence.

Final verdict:

> **PASS / ON_PLAN**

No correctness blocker remains.

## Accepted authority boundaries

- Runtime Core remains the sole Task lifecycle authority.
- Task result is read only from the durable `TaskView.result` projection.
- Task feedback is read only from `RuntimeCore.list_task_feedback(task_id)`.
- Result or feedback is never used to infer or mutate Task lifecycle.
- Missing Task feedback lookup is not ambiguous: it raises
  `TaskNotFoundError`.
- Feedback ordering remains durable Runtime sequence order.
- CLI and FastAPI expose read-only feedback only.
- OpenAPI and generated TypeScript describe the same
  `TaskFeedbackView[]` projection.
- Mission Control feedback loading uses an independent selected-Task generation
  gate, so a late Task A response cannot populate Task B.
- Feedback loading is separate from worktree and execution-control gates.
- No feedback mutation, streaming, SSE/WebSocket, provider-private transcript,
  execution/lifecycle, Electron/Tauri, or native path entered the slice.

## Provider-data boundary

The reviewer inspected Codex normalization and confirmed the displayed durable
projection does not expose provider-private type/thread identifiers or a raw
stdout/stderr transcript. Mission Control receives only normalized Runtime
result and feedback projections.

## Restart/browser evidence

The restarted Runtime acceptance used a durable SUCCEEDED Task whose execution
context was closed before the web Runtime started.

The browser directly displayed:

- SUCCEEDED lifecycle state;
- durable result summary `vertical slice complete`;
- feedback sequence 1 `inspected runtime` with `step=1`;
- feedback sequence 2 `verified persistence` with `step=2`;
- no active worktree binding.

No Events/Inspector reconstruction was required.

## Final gates

- `npm --prefix frontend test` — **16 passed**
- `npm --prefix frontend run typecheck` — PASS
- `npm --prefix frontend run build` — PASS
- `uv run pytest -q` — **198 passed**
- `uv run ruff check .` — PASS
- `git diff --check` — PASS

Only the pre-existing Starlette/httpx deprecation warning remains.

## Non-blocking observation

The stale-feedback selection property reuses the generic selected-detail gate
unit test rather than adding a separate App-level delayed-feedback fetch test.
The same gate is independently instantiated for feedback and real browser
acceptance exercised the durable outcome surface, so this does not block
Checkpoint R.

## Acceptance

Checkpoint R is accepted as **PASS / ON_PLAN**.

Phase 21 — Durable Task outcome surface is complete.
