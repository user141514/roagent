# Runtime V1.1 Recovery Specification

Status: post-V1 recovery slice
Base: accepted Runtime V1 at `694234c`

## Claim

RoAgent must let a local operator recover a Task that is stranded in `running` or
`cancelling` after the provider/transport identity is no longer trustworthy,
without blind retry and without allowing FastAPI, CLI, or UI to become a second
lifecycle authority.

This slice does not introduce a durable `UNKNOWN` lifecycle state. The existing
command replay fence, Task state, and execution incarnation remain authoritative.

## Model

A stranded execution has four relevant facts:

1. Runtime Core already accepted the start or cancellation-request command.
2. The Task is still non-terminal (`running` or `cancelling`).
3. The Task has one durable current `incarnation_id`.
4. The operator has independently established that the external effect is
   quiescent and therefore may no longer mutate the claimed resource.

Reconciliation is an explicit administrative transition accepted by Runtime Core.
It is not adapter evidence and it is not inferred from a missing PID, missing
provider registry entry, lease expiry, timeout, or transport loss.

## Invariants

1. Runtime Core is the only acceptance authority for reconciliation.
2. Reconciliation requires the exact current `incarnation_id`.
3. Reconciliation requires an explicit `external_effect_quiescent=true`
   attestation plus a non-empty reason.
4. Allowed transitions are deliberately conservative:
   - `running -> failed`
   - `cancelling -> cancelled`
5. Reconciliation cannot create `succeeded`; success still requires trusted
   `adapter.result` evidence.
6. A stale incarnation, terminal Task, pending Task, or false/missing quiescence
   attestation has no effect.
7. The accepted reconciliation records an operator-attested observation bound to
   the Task incarnation and stores that observation as terminal evidence.
8. Active ResourceClaims and liveliness leases are released in the same
   transaction as the terminal Task transition.
9. Stable `command_id` replay returns the original receipt and creates no
   duplicate observation, event, or release.
10. CLI/FastAPI/UI may request reconciliation but never write lifecycle,
    observation, claim, or lease state directly.

## Counterexample

A browser holds a stale Task view for incarnation A while the Task has already
started incarnation B. If that browser submits a recovery request, Runtime Core
must reject the incarnation mismatch and leave B untouched.

A live external process may also still be mutating the worktree even though the
provider registry is missing. Therefore missing process identity alone is never
sufficient; the recovery request must explicitly attest external quiescence.

## Command

`reconcile_stranded_task` accepts:

- `command_id`
- `task_id`
- `incarnation_id`
- `external_effect_quiescent` (must be exactly `true`)
- `reason` (trimmed, non-empty)

Runtime Core derives the terminal state from the current Task state. The caller
does not choose an arbitrary terminal outcome.

## Operator surfaces

V1.1 may expose the same command through:

- CLI: `roagent task reconcile`
- FastAPI: `POST /tasks/{task_id}/reconcile`
- Runtime Inspector: explicit recovery control showing the current state and
  incarnation before submission.

The UI must require deliberate confirmation and must refresh the Task from the
API after the command. It owns no recovery state machine.

## Acceptance

The slice is complete when tests prove:

1. stranded `running` reconciles to `failed`;
2. stranded `cancelling` reconciles to `cancelled`;
3. terminal transition stores operator-attested incarnation-bound evidence;
4. claims and leases are released transactionally;
5. command replay is idempotent;
6. stale incarnation is rejected with no state change;
7. pending/terminal Tasks are rejected;
8. `external_effect_quiescent != true` is rejected;
9. no reconciliation path can mark a Task `succeeded`;
10. restart reconstructs the reconciled terminal state;
11. CLI/FastAPI expose only the Runtime Core reconciliation command;
12. full Python tests, ruff, strict TypeScript typecheck, Vite build, and
    `git diff --check` pass.

## Deferred

- automatic reconciliation from provider-specific process discovery;
- remote/distributed reconciliation;
- authenticated multi-user operator identity;
- success reconstruction from arbitrary worktree contents;
- provider process-tree cleanup improvements.
