# Checkpoint P Status — Live Execution Observability and Control

Status: **PASS / ON_PLAN**

Date: 2026-10-07  
Branch: `feat/mission-control-bilingual-v2`  
Authority: `docs/MISSION_CONTROL_EXECUTION_OBSERVABILITY_V1_SPEC.md`

## Independent review

Checkpoint P was executed as an independent **read-only OMP** review through
Orca.

The first review deliberately failed on three concurrency blockers:

1. an older RUNNING Task GET could overwrite a newer CANCELLED projection;
2. a worktree response for Task A could arrive after selecting Task B and
   overwrite B's detail;
3. one hung observation GET could prevent final reread and keep the local Run
   operation lock forever.

All three were fixed before the focused re-audit.

The final independent verdict is:

> **PASS / ON_PLAN**

No correctness blocker remains.

## Accepted invariants

- Runtime Core remains the sole Task lifecycle authority.
- The long Run POST is execution transport, never Task-state truth.
- Mission Control obtains live and final Task state through authoritative GETs.
- A per-Task request-generation coordinator rejects stale direct Task responses.
- Older Task inventory responses cannot overwrite newer direct or mutation
  projections.
- Task mutations establish a generation barrier before the external request and
  successful mutation responses advance the authoritative UI projection.
- Worktree detail commits only when both request generation and selected Task
  identity still match.
- Startup observation GETs race against Run settlement and a bounded timeout.
- Final authoritative GET is timeout bounded.
- Duplicate Run and Cancel are synchronously locked before any async boundary.
- Background observation can update Task A's inventory row but cannot hijack a
  selected Task B panel.
- No request-generation value becomes durable lifecycle truth.
- No backend, OpenAPI, generated-client, streaming, WebSocket/SSE, Electron,
  Tauri, or native scope entered the slice.

## Regression coverage

The frontend test suite now includes execution-control regressions for:

1. duplicate operation lock before an async boundary;
2. stale direct Task observation rejected after newer cancellation;
3. stale Task inventory rejected after newer cancellation;
4. stale worktree detail rejected after selection change;
5. RUNNING observed before the long Run request settles;
6. hung startup observation preempted by Run settlement;
7. hung final authoritative read bounded by timeout;
8. authoritative CANCELLED state winning over Run-request transport error.

Combined with the Phase 18 Agent-recovery/concurrency suite:

`npm --prefix frontend test` — **16 passed**

The independent reviewer reran the same frontend tests and confirmed all 16 pass.

## Real browser evidence

The production-built Mission Control was exercised against a disposable
schema-v3 Runtime on `127.0.0.1:8013` with a deliberately slow cancelable test
adapter.

Final fence-safe Task:

`task_5ebf100f00d44cb09f1b7bb742d856fe`

Observed:

- PENDING before Run;
- browser Run click;
- RUNNING became visible while the original Run POST remained in flight;
- Cancel became enabled in the same selected Task page;
- non-null execution incarnation and active worktree were visible;
- while Task3 remained RUNNING, the operator selected cancelled Task2 and waited;
- Task2 remained selected and its worktree remained null;
- Task3 continued RUNNING only in its inventory row;
- returning to Task3 still exposed Cancel;
- browser Cancel click;
- Runtime events:
  1. `task.started`
  2. `task.cancellation.requested`
  3. `observation.recorded` with `adapter.cancelled`
  4. `task.cancelled`
- final Runtime and UI state: CANCELLED;
- active worktree binding released.

This covers the live RUNNING surface, selection isolation, concurrent Cancel, and
terminal worktree release after the concurrency fixes.

## Full gates

After all Checkpoint P blocker fixes:

- `npm --prefix frontend test` — **16 passed**
- `npm --prefix frontend run typecheck` — PASS
- `npm --prefix frontend run build` — PASS
- `uv run pytest -q` — **190 passed**
- `uv run ruff check .` — PASS
- `git diff --check` — PASS

Only the pre-existing Starlette/httpx deprecation warning remains.

## Acceptance

Checkpoint P is accepted as **PASS / ON_PLAN**.

Phase 19 — Live execution observability and control is complete.
