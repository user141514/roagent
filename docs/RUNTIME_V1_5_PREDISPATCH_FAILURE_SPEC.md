# Runtime V1.5 Pre-dispatch Failure Specification

Status: post-V1.4 execution-correctness slice  
Base: accepted V1.4 operator inventory at Checkpoint I

## Objective

Prevent a Task from remaining falsely `running` when an AgentAdapter can prove
that execution was rejected before any external effect was dispatched.

This slice does not redesign general provider failure handling. It adds exactly
one conservative failure class:

> adapter proved that no external execution was started.

Timeout, transport loss, unknown process identity and any failure after possible
dispatch remain UNKNOWN/reconciliation territory.

## Current failure

The supported run path is:

```text
RuntimeCore.start_task
  -> Task pending -> running
  -> acquire liveliness lease
  -> AgentAdapter.start_task
```

`start_task` correctly validates the active Agent and exactly one active
worktree claim before committing `running`.

However, if the adapter then rejects execution during local preflight (for
example the bound worktree directory does not exist), the exception currently
escapes Supervisor while the durable Task remains `running`.

That durable state is incorrect because the adapter can prove no subprocess or
other external effect was dispatched.

## New adapter signal

Add provider-independent exception:

`AdapterStartRejected`

Contract:

- raised only by `AgentAdapter.start_task` before any external effect is
  dispatched;
- the adapter guarantees that retry uncertainty does not exist for that
  attempted external start;
- contains a human-readable reason;
- must never be used for timeout, connection loss after dispatch, duplicate
  process identity, unknown provider state or any condition where an external
  effect may already exist.

Provider-specific adapters may translate only proven pre-dispatch failures into
this type.

## Evidence model

Runtime Core remains the only authority that may fail the Task.

Add observed adapter evidence:

```text
classification = observed
source         = agent-adapter
kind           = adapter.start_rejected
subject_id     = task_id
incarnation_id = current execution
value = {
  "rejected": true,
  "external_effect_started": false,
  "reason": <non-empty string>
}
```

This evidence is admissible for `TaskState.RUNNING -> FAILED`.

Existing `adapter.lost` evidence remains admissible and unchanged.

## Supervisor behavior

When `AgentAdapter.start_task` raises `AdapterStartRejected`:

1. Supervisor records `adapter.start_rejected` observed evidence bound to the
   current Task incarnation.
2. Supervisor calls the existing Runtime Core failure transition using that
   evidence.
3. Runtime Core atomically:
   - moves the Task to `failed`,
   - releases active ResourceClaims,
   - releases active liveliness leases,
   - records `task.failed`.
4. Supervisor re-raises the original rejection to the operator/API caller so
   the immediate request still reports why execution did not start.

The durable state therefore says `failed`, not `running`.

## UNKNOWN boundary

The following behavior is explicitly preserved:

- `TimeoutError` after start dispatch keeps Task `running`;
- active ResourceClaim remains held;
- liveliness/reconciliation owns later resolution;
- restart never blindly replays the external start;
- generic/unknown adapter exceptions are not automatically converted to
  pre-dispatch failure.

## Codex adapter mapping

V1.5 maps only failures that occur before subprocess creation and are proven
safe:

- Task/worktree identity mismatch;
- unsupported execution Resource kind;
- bound worktree path does not exist or is not a directory.

Do **not** map duplicate process-record detection to `AdapterStartRejected`;
an existing process record is evidence that an external execution identity may
already exist.

Do **not** change timeout or non-zero process-exit semantics in this slice.

## Invariants

1. Runtime Core remains sole Task lifecycle authority.
2. Adapter exception alone never writes Task state.
3. Automatic failure requires incarnation-bound `OBSERVED` adapter evidence.
4. `adapter.start_rejected` requires
   `external_effect_started == false` and `rejected == true`.
5. Wrong Task/incarnation/reported evidence cannot fail a Task.
6. Accepted pre-dispatch failure releases ResourceClaim and liveliness lease in
   the same terminal transaction.
7. Timeout/unknown external effects remain running and ownership-preserving.
8. Command/evidence replay remains idempotent.
9. No retry is introduced.

## Acceptance

1. A fake adapter raising `AdapterStartRejected` causes a run request to raise
   that error while durable Task state becomes `failed`.
2. The failure evidence is `observed / agent-adapter /
   adapter.start_rejected` and bound to the active incarnation.
3. The active worktree claim and liveliness lease are released.
4. Restart reconstructs the same failed state.
5. Reported or malformed start-rejected evidence is rejected.
6. Existing timeout tests remain unchanged and green.
7. Codex missing-worktree preflight raises `AdapterStartRejected` before
   subprocess creation.
8. Codex duplicate process identity is not converted to pre-dispatch rejection.
9. Full Python tests, ruff and `git diff --check` pass.
10. Independent OMP audit returns PASS / ON_PLAN before Checkpoint J.

## Deferred

- immediate classification of non-zero provider process exit;
- provider protocol/result parse failure semantics;
- Task provisioning / pending-Task abandonment;
- Electron/native folder selection;
- generalized execution-failure taxonomy.
