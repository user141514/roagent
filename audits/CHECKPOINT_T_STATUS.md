# Checkpoint T Status — Session-Independent Selected Task Convergence

Status: **PASS / ON_PLAN**

Date: 2026-10-07  
Branch: `feat/mission-control-bilingual-v2`  
Authority: `docs/MISSION_CONTROL_TASK_CONVERGENCE_V1_SPEC.md`

## Independent review

Checkpoint T was executed as an independent **read-only OMP** review through
Orca.

The first review found one real concurrency blocker:

- the selected Task monitor could receive a delayed Task response after
  deselection/effect cleanup;
- `monitorTaskProjection()` would later reject it, but the shared Task snapshot
  coordinator had already committed it to the inventory.

Acceptance was blocked.

The fix moved the selection/effect predicate into the actual coordinator commit
admission boundary.

Focused re-audit verdict:

> **PASS / ON_PLAN**

No correctness blocker remains.

## Accepted invariants

- Runtime Core remains the sole Task lifecycle authority.
- The generic selected Task monitor performs read-only authoritative GETs.
- It cannot start, retry, cancel, reconcile or complete execution.
- Current-page Run/Cancel retain the existing Phase 19 request-aware observer.
- The generic monitor is disabled while that page owns an in-flight Run/Cancel.
- Monitoring is scoped to the Tasks workspace and one selected non-terminal
  Task.
- PENDING, RUNNING and CANCELLING remain observable non-terminal states.
- SUCCEEDED, FAILED and CANCELLED stop the monitor.
- Transient observation failure creates no lifecycle conclusion.
- Individual reads are timeout bounded.
- No global all-Task polling, WebSocket/SSE, service-worker or browser durable
  execution owner is introduced.

## Stale-response admission

`createTaskSnapshotCoordinator().observe(...)` now accepts an optional
`shouldCommit()` predicate.

A fetched snapshot commits only when:

1. its per-Task generation ticket is still current; and
2. the caller's commit predicate is still true.

The selected Task monitor supplies a predicate requiring both:

- its React effect is still active; and
- the same Task remains selected.

Therefore a response arriving after workspace leave, Task reselection or effect
cleanup cannot update either the selected panel or the Task inventory row.

Existing direct Task observations preserve their prior behavior through the
default `shouldCommit = true`, and existing mutation barriers remain intact.

## Regression coverage

Frontend monitor/concurrency coverage now includes:

- external PENDING -> RUNNING -> terminal convergence;
- transient read failure then retry;
- delayed monitor response after selection cleanup produces no monitor commit;
- composed monitor + Task coordinator path also rejects that delayed commit at
  the coordinator boundary;
- existing stale direct Task, stale inventory, worktree/evidence selection,
  duplicate operation and bounded Run observation regressions.

Final frontend result:

`npm --prefix frontend test` — **22 passed**

## Cross-client browser evidence

A disposable slow/cancelable Runtime was served on
`http://127.0.0.1:8018/`.

Browser page A selected a PENDING Task but did not mutate it.

An external HTTP client started the Task. Page A automatically converged to
RUNNING with incarnation, worktree and Cancel visible.

Page A was closed. A fresh page B opened while the Task was already RUNNING and
reconstructed that state.

An external HTTP client cancelled the Task. Page B automatically converged to:

- CANCELLED;
- durable `adapter.cancelled` evidence;
- `{"cancelled": true}` value;
- no active worktree binding.

No local browser mutation drove either lifecycle transition.

## Final gates

- frontend tests — **22 passed**
- TypeScript typecheck — PASS
- production build — PASS
- Python suite — **205 passed**
- Ruff — PASS
- `git diff --check` — PASS

Only the existing Starlette/httpx deprecation warning remains.

## Acceptance

Checkpoint T is accepted as **PASS / ON_PLAN**.

Phase 23 — Session-independent selected Task convergence is complete.
