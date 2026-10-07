# Checkpoint V Status — Runtime Reconnect Rehydration

Status: **PASS / ON_PLAN**

Date: 2026-10-07  
Branch: `feat/mission-control-bilingual-v2`  
Authority: `docs/MISSION_CONTROL_RUNTIME_REHYDRATION_V1_SPEC.md`

## Independent review

Checkpoint V was executed as an independent **read-only OMP** audit through
Orca.

The first review correctly blocked acceptance on two stale-commit races:

1. an older reconnect inventory batch could finish after a newer reconnect and
   overwrite Goals/Artifacts/Topics;
2. reconnect detail refresh could capture a Goal/Artifact/Channel selection,
   then later commit that old object after the operator had changed selection.

Both blockers were fixed and covered by focused regression tests.

Focused re-audit verdict:

> **PASS / ON_PLAN**

No correctness blocker remains.

## Inventory batch admission

One stable reconnect inventory coordinator now owns a monotonic batch generation.

Every inventory refresh receives:

- a batch ticket;
- the reconnect effect's `shouldCommit()` predicate.

A response may commit only when:

1. its batch ticket is still the newest batch; and
2. the reconnect effect is still active.

This admission is checked before Task/Goal/Artifact/Topic/error projection
commits.

Agent refresh receives the same predicate in addition to its existing Agent
generation fence.

Task inventory remains additionally protected by the existing Task snapshot
coordinator.

Therefore stale reconnect responses cannot overwrite a newer inventory
projection or commit after cleanup.

## Selected-detail admission

Reconnect selection is represented explicitly as one of:

- Goal;
- Artifact;
- Task Artifacts;
- Channel;
- none.

The reconnect helper rechecks the captured selection before dispatching a detail
loader.

Each detail loader also owns its own generation gate and evaluates the reconnect
predicate again immediately before any error or data `setState`.

Thus a selection change while a request is in flight invalidates the old
response at the actual commit boundary.

Selected Task remains excluded and continues to be owned by Phase 23's
selected-Task convergence monitor.

## Regression coverage

Focused reconnect tests now prove:

- older reconnect inventory batch cannot commit after a newer batch starts;
- reconnect inventory commit is fenced after cleanup;
- an old selected projection is not refreshed after selection changes;
- an in-flight selected detail response cannot commit after selection changes;
- retry count remains bounded;
- cleanup stops future retries.

Existing Agent and Task generation-fence tests remain green.

Final frontend result:

- `npm --prefix frontend test` — **33 passed**

## Real browser evidence

The same open Goals page survived Runtime stop/offline mutation/restart cycles.

Observed without page reload:

- Existing Goals: **0 -> 1** after offline Goal creation;
- selected Goal Bound Tasks: **0 -> 1** after offline Task creation.

These mutations were written directly to the same SQLite database while the
Runtime daemon was offline; the browser only reread authoritative Runtime
projections after reconnect.

## Final gates

- frontend tests — **33 passed**
- TypeScript typecheck — PASS
- production build — PASS
- Python suite — **205 passed**
- Ruff — PASS
- `git diff --check` — PASS

Only the existing Starlette/httpx deprecation warning remains.

## Scope

No Runtime Core transition changed.
No FastAPI/OpenAPI/generated-client change was introduced.
No execution retry or lifecycle inference was introduced.
No continuous global inventory polling was introduced.
No Events auto-refresh was introduced.
No WebSocket/SSE/service-worker/browser restart ownership was introduced.

## Acceptance

Checkpoint V is accepted as **PASS / ON_PLAN**.

Phase 25 — Runtime reconnect rehydration is complete.
