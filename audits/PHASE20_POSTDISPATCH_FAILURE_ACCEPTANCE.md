# Phase 20 — Proven Post-Dispatch Failure Acceptance

Status: implementation complete, pending Checkpoint Q acceptance

Date: 2026-10-07  
Branch: `feat/mission-control-bilingual-v2`  
Authority: `docs/RUNTIME_V1_8_POSTDISPATCH_FAILURE_SPEC.md`

## Problem reproduced

Before Phase 20, a Task entered RUNNING before provider execution. If the
provider then raised a non-timeout exception, Supervisor re-raised the exception
but did not immediately submit any failure evidence.

Codex already exposed terminal non-zero process exit through
`observe_task(...).lost=true`. Runtime Core already accepted trusted,
incarnation-bound `adapter.lost` observations as failure evidence. However,
the only production implementation that converted such observations to FAILED
was `Supervisor.reconcile_liveliness()`, and that method had no production
caller outside tests.

The result was a product dead end: a provider execution could be known terminal
and lost while the durable Task remained RUNNING indefinitely.

## Implemented boundary

Supervisor now distinguishes three execution-error classes after Runtime Core
has accepted the start transition.

### AdapterStartRejected

Existing pre-dispatch behavior is unchanged.

The Task fails through trusted `adapter.start_rejected` evidence.

### TimeoutError

Existing UNKNOWN behavior is unchanged.

Supervisor does not call `observe_task()` in the new path. The Task remains
RUNNING and ownership remains held for later conservative reconciliation.

### Other post-dispatch exceptions

Supervisor rereads the Task and, only if it is still the same RUNNING
incarnation, performs one immediate adapter observation.

- observation unavailable -> preserve RUNNING;
- `lost=false` -> preserve RUNNING;
- `lost=true` -> reread the Task after the awaited observation;
- only if that second reread is still the same RUNNING incarnation does
  Supervisor record existing `adapter.lost` evidence and call
  `RuntimeCore.fail_task()`.

The original provider exception is always re-raised to the immediate caller.

The second reread prevents an in-flight loss observation from racing a newer
operator cancellation into FAILED.

## Codex terminal protocol mapping

A Codex subprocess that has already exited successfully at the OS level can
still fail the adapter protocol, for example if terminal JSONL has no final
agent message or no completed turn.

After Phase 20, such a terminal protocol error marks the registered Codex
execution as lost unless cancellation had already been requested.

Execution timeout is unchanged: the subprocess remains registered and
potentially alive, so it remains UNKNOWN rather than being reclassified as
loss.

## Focused regression evidence

Focused suite after the final concurrency hardening:

- confirmed post-dispatch loss -> FAILED immediately;
- unconfirmed loss -> RUNNING;
- observation failure -> original execution exception + RUNNING;
- timeout/UNKNOWN contract unchanged;
- concurrent cancellation wins over loss observation;
- Codex protocol failure after process exit reports `lost=true`;
- Supervisor + real `CodexExecAdapter` terminal protocol failure closes to
  FAILED;
- existing Codex process-control semantics remain green.

Result: **21 passed**.

## Real API acceptance

Disposable database:

`C:\Users\Administrator\AppData\Local\Temp\roagent-phase20-postdispatch.sqlite3`

Disposable Runtime:

`http://127.0.0.1:8014`

Adapter behavior:

1. Runtime accepts the Task start;
2. provider execution raises a synthetic terminal error;
3. `observe_task()` returns `lost=true, alive=false`.

API Task:

`task_e4ee5ef148854a3796cfe02a4614b87b`

Observed:

- `POST /tasks/<id>/run` -> HTTP 500 / provider error remains visible;
- authoritative Task -> `failed`;
- non-null incarnation;
- evidence -> `adapter.lost`, `observed`, `agent-adapter`, same
  incarnation;
- `GET /tasks/<id>/worktree` -> `ResourceClaimRequiredError`;
- events:
  1. `task.started`
  2. `observation.recorded` with `adapter.lost`
  3. `task.failed`.

This proves durable closure does not hide the immediate provider error.

## Real Mission Control acceptance

Browser Task:

`task_8affd78e117e42c6befe3965ae98314f`

The production-built Mission Control was opened in a real Edge tab and the
operator selected the PENDING Task.

Before Run:

- status: `Pending`;
- active worktree claim visible;
- Run button available.

The operator clicked `运行 / Run`.

After the provider terminal failure:

- inventory row -> `失败 / Failed`;
- selected Task -> `失败 / Failed`;
- incarnation remains visible;
- evidence observation id is visible;
- worktree -> `No active worktree binding`;
- immediate transport/provider error remains visible as `Internal Server Error`.

Runtime API simultaneously reported `state=failed`.

## Restart reconstruction

After the 8014 daemon was terminated and its test browser tab was closed, the
same SQLite database was reopened offline.

Both API and Mission Control Tasks reconstructed as FAILED with:

- the same durable incarnation;
- `ObservationClass.OBSERVED`;
- source `agent-adapter`;
- kind `adapter.lost`;
- `lost=true`;
- evidence incarnation matching Task incarnation;
- ResourceClaim row with non-null `released_at`;
- liveliness lease row with non-null `released_at`.

This proves the terminal state and ownership release are durable Runtime Core
facts, not daemon memory or UI state.

## Scope

No Task state was added.
No schema migration was added.
No evidence kind was added.
No blind retry was added.
No timeout/UNKNOWN behavior was relaxed.
No background reconciliation daemon was introduced.
