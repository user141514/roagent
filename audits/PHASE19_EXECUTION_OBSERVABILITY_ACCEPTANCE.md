# Phase 19 Live Execution Observability Acceptance

Status: implementation complete, pending Checkpoint P acceptance

Date: 2026-10-07  
Branch: `feat/mission-control-bilingual-v2`  
Authority: `docs/MISSION_CONTROL_EXECUTION_OBSERVABILITY_V1_SPEC.md`

## Problem reproduced

The supported FastAPI Run route awaits `Supervisor.run_task()` to completion.

Runtime Core transitions the Task to RUNNING synchronously before provider
execution begins, but the pre-Phase-19 Mission Control awaited the long Run
response without rereading the Task.

Therefore a long-running Task could be authoritatively RUNNING while the same UI
still rendered PENDING and did not expose Cancel.

## Implementation

`frontend/src/task-execution.ts` adds presentation-only execution observation
and request-order controls.

The Run observer:

1. starts the existing long Run request;
2. polls authoritative `GET /tasks/{task_id}` only for the startup transition;
3. commits observed Task snapshots;
4. stops startup polling once the Task leaves PENDING;
5. awaits the original long request;
6. performs one final authoritative GET;
7. returns the final Task plus any transport/request error separately.

The long Run response is never used as Task lifecycle truth.

Mission Control uses the observed snapshots to update the runtime Task inventory
and, only when the same Task remains selected, the selected Task detail.

## Duplicate-operation protection

Run and Cancel each use a synchronous per-Task operation lock.

The lock is acquired before the first async boundary. A second click against the
same Task is rejected even before React has rendered the disabled state.

The visible disabled state remains presentation only; Runtime Core still owns
lifecycle acceptance and idempotency.

## Checkpoint P blocker fixes

The first independent Checkpoint P review identified three real concurrency
defects.

### 1. Stale Task GET after Cancel

An older RUNNING GET could complete after Cancel committed CANCELLED and overwrite
the newer projection.

Fix:

- all direct Task observations share a per-Task request-generation coordinator;
- mutations invalidate older tickets before the request begins;
- successful mutation responses commit with a newer authoritative ticket;
- stale direct GET responses cannot commit.

Task inventory refresh also carries a request ticket and merges around any Task
that already has a newer direct/mutation projection.

### 2. Stale worktree detail after selection change

A worktree request for Task A could resolve after the operator selected Task B
and overwrite Task B's detail panel.

Fix:

- worktree detail has an independent latest-request generation;
- commit requires both a current request generation and the same Task still
  selected;
- selection changes and terminal-state clears invalidate older detail requests.

### 3. Hung observation promise

A single hung Task GET could previously block startup observation forever despite
the nominal poll count.

Fix:

- each startup GET is raced against Run-request settlement and an observation
  timeout;
- a hung startup GET cannot block the final reread;
- the final authoritative GET is also timeout bounded;
- a bounded observation failure releases the local Run lock instead of hanging
  indefinitely;
- any timed-out background response is still fenced from newer Task mutations.

## Cancellation race handling

The long Run request may terminate with a provider/process error after a
concurrent Cancel terminates the underlying execution.

Mission Control performs a final authoritative Task GET after the Run request
settles.

If Runtime Core reports RUNNING, CANCELLING, CANCELLED, or SUCCEEDED, that state
wins over the stale Run-request transport result. In particular, provider
termination during Cancel cannot regress a CANCELLED Task back to an error-only
UI projection.

## Frontend tests

`npm --prefix frontend test` covers:

- synchronous operation lock rejects duplicate acquisition;
- older Task observation cannot overwrite newer cancellation;
- older Task inventory cannot overwrite newer cancellation;
- worktree response is rejected after selected Task changes;
- RUNNING becomes observable before the long Run promise settles;
- hung startup observation is preempted when the Run request settles;
- hung final authoritative read is bounded;
- authoritative CANCELLED state wins over a Run-request error.

Combined with Phase 18 recovery tests, frontend result is **16 passed**.

## Real browser acceptance

A disposable schema-v3 Runtime was served at `127.0.0.1:8013` using the
production-built Mission Control plus a deliberately slow cancelable test
adapter.

The test adapter blocks provider completion until Cancel.

### Final-build fence-safe Task

`task_5ebf100f00d44cb09f1b7bb742d856fe`

Initial authoritative state:

`PENDING`

The operator selected the Task in a real Edge tab and clicked:

`运行 / Run`

Before the long Run request settled, Mission Control displayed:

- inventory state: `运行中 / Running`;
- selected Task state: `运行中 / Running`;
- non-null execution incarnation;
- existing worktree binding;
- enabled `取消执行 / Cancel execution` button.

Runtime API simultaneously returned `state=running`.

### Selection isolation

While Task3 remained RUNNING, the operator selected the previously cancelled
Task2.

After waiting while Task3's background Run observation remained active:

- selected panel still showed Task2;
- Task3 remained RUNNING only in its inventory row;
- background observation did not reselect/hijack Task3;
- Task2 worktree detail remained `null`.

The operator then selected Task3 again and Cancel remained available.

### Cancel from the same page

The operator clicked:

`取消执行 / Cancel execution`

Mission Control converged to:

- inventory state: `已取消 / Cancelled`;
- selected Task state: `已取消 / Cancelled`;
- `取消请求已完成 / Cancel completed`;
- no active worktree binding;
- recorded cancellation evidence observation.

Runtime API final state was `cancelled`.

Runtime event sequence:

1. `task.started`
2. `task.cancellation.requested`
3. `observation.recorded` with `adapter.cancelled`
4. `task.cancelled`

This proves Cancel became reachable while the original Run request was still in
flight, selection remained isolated, and the final authoritative cancellation
projection won over provider termination of that request.

## Full gates

After the concurrency hardening:

- `npm --prefix frontend test` — **16 passed**
- `npm --prefix frontend run typecheck` — PASS
- `npm --prefix frontend run build` — PASS
- `uv run pytest -q` — **190 passed**
- `uv run ruff check .` — PASS
- `git diff --check` — PASS

Only the pre-existing Starlette/httpx deprecation warning remains.

## Scope

No Runtime Core transition changed.
No FastAPI route changed.
No OpenAPI/generated-client contract changed.
No WebSocket/SSE execution transport was introduced.
No Electron/Tauri/native scope entered this slice.
