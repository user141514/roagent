# Phase 25 Runtime Reconnect Rehydration Acceptance

Status: implementation complete, pending Checkpoint V acceptance

Date: 2026-10-07  
Branch: `feat/mission-control-bilingual-v2`  
Authority: `docs/MISSION_CONTROL_RUNTIME_REHYDRATION_V1_SPEC.md`

## Problem reproduced

Phase 24 corrected browser health after Runtime stop/restart, but the normal data
surfaces could remain stale after reconnect.

A page opened while Runtime was unavailable could later show Ready while its
Goals/Tasks/Artifacts/Channels inventory still reflected failed startup reads.

Selected Goal/Artifact/Channel detail had the same one-shot-read limitation.

## Implementation

`frontend/src/runtime-rehydration.ts` adds
`rehydrateRuntimeInventory()`.

The helper:

- performs at most three authoritative refresh attempts;
- waits 250 ms between failed attempts;
- returns success/failure only;
- stops before another attempt once React cleanup makes the operation inactive;
- owns no durable Runtime data.

Mission Control triggers this sequence only when the shared health projection
enters `ready`.

A health tick that remains `ready` does not retrigger full-inventory refresh.

## Rehydrated projections

The existing inventory refresh remains authoritative for:

- Agents;
- Goals;
- Tasks;
- Artifacts;
- Topics.

After inventory success, the currently visible selected detail is reread once
for:

- Goal + bound Tasks;
- Artifact or Task Artifacts;
- Channel detail.

Selected Task is deliberately excluded because Phase 23 already provides
bounded selected-Task convergence.

Events remain explicit/manual diagnostic refresh.

## Unit tests

Rehydration-specific coverage proves:

1. transient refresh failure retries and the next attempt may succeed;
2. cleanup stops the retry sequence before another attempt;
3. repeated failures stop at the configured maximum attempt count.

Combined frontend result before final Checkpoint V gates:

`npm --prefix frontend test` — **33 passed**

## Real browser acceptance

Disposable SQLite database:

`C:\Users\Administrator\AppData\Local\Temp\roagent-phase25-rehydrate.sqlite3`

Runtime origin:

`http://127.0.0.1:8020/`

One real Edge page remained open throughout each reconnect cycle.

### Cycle 1 — inventory rehydration

Initial page state in the Goals workspace:

- Runtime Ready;
- Existing Goals = **0**;
- no Goal selected.

The exact 8020 listener was stopped.

While the Runtime daemon was offline, CLI opened the same SQLite database and
created:

`Recovered after reconnect`

with Goal id:

`goal_eae899c1a1094d0e999f93135e27a3e1`

The same Runtime origin was then restarted.

The browser page was not reloaded.

After health returned to Ready and the bounded rehydration sequence ran:

- Existing Goals automatically changed **0 -> 1**;
- `Recovered after reconnect` appeared in the live inventory.

The browser itself did not create or manually refresh the Goal.

### Cycle 2 — selected Goal detail rehydration

The production-built page was loaded once with the final Phase 25 code and the
Goal above was selected.

Initial selected Goal detail showed:

- Goal title: `Recovered after reconnect`;
- Bound Tasks = **0**.

The exact 8020 listener was stopped again while that Goal remained selected.

While offline, CLI created and activated `Reconnect QA Agent`, then created a
Task bound to the selected Goal:

`Offline task appears after reconnect`

Task id:

`task_49c9a9c48e964bcf851b3f5d758147e5`

The same Runtime origin was restarted.

The browser page was not reloaded and no Goal button was clicked again.

After reconnect rehydration:

- the Goal remained selected;
- Bound Tasks automatically changed **0 -> 1**;
- `Offline task appears after reconnect` appeared in the selected Goal detail.

This proves reconnect recovery refreshes both browse inventory and the current
selected read projection.

## Scope

No Runtime Core transition changed.
No FastAPI/OpenAPI/generated-client surface changed.
No execution mutation was retried.
No continuous all-inventory polling was introduced.
No Events auto-refresh was added.
No WebSocket/SSE/service-worker path was introduced.
No browser Runtime restart/repair ownership was introduced.

## Gates before Checkpoint V

After implementation and live acceptance:

- frontend rehydration/health/concurrency tests — **33 passed**
- TypeScript typecheck — PASS
- production build — PASS
- Python suite — **205 passed**
- Ruff — PASS
- `git diff --check` — PASS

Final gates are rerun immediately before Checkpoint V.
