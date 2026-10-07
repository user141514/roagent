# Runtime V1.8 — Proven Post-Dispatch Execution Failure

Status: implementation slice

## Problem

Runtime Core commits a Task to RUNNING before provider execution starts.

Before this slice, Supervisor handled one deterministic failure class
immediately: `AdapterStartRejected`, which proves no external start effect was
dispatched.

For later adapter exceptions, Supervisor simply re-raised the exception. This
was conservative for ambiguous effects, but it also left a gap when the adapter
could immediately prove that the dispatched execution had already terminated
and was lost.

The existing `reconcile_liveliness()` path can convert trusted
`adapter.lost` evidence into RUNNING -> FAILED, but it has no production caller
outside tests. Therefore a provider that exited non-zero (or exited with
terminally invalid protocol output) could remain durably RUNNING indefinitely
unless a human later used a broader stranded-execution recovery path.

## Authority boundary

Runtime Core remains the sole Task lifecycle authority.

This slice introduces no new Task state, schema, failure transition, or evidence
kind.

The existing trusted evidence contract is reused:

- classification: `observed`
- source: `agent-adapter`
- kind: `adapter.lost`
- exact Task id and incarnation binding
- value: `lost=true`

Only Runtime Core `fail_task()` may accept that evidence and commit FAILED.

## Supervisor behavior

After a Task has entered RUNNING and acquired its liveliness lease:

### Pre-dispatch rejection

Existing behavior is unchanged.

`AdapterStartRejected` records `adapter.start_rejected` and fails the Task.

### Dispatch-time timeout / UNKNOWN

Existing behavior is unchanged.

`TimeoutError` is re-raised without an additional adapter observation.

The Task remains RUNNING, its ResourceClaim remains held, and its liveliness
lease remains active for later conservative reconciliation.

### Other post-dispatch exception

Supervisor performs exactly one immediate `observe_task()` call, but only if
the durable Task still has the same RUNNING incarnation.

- observation unavailable / raises -> preserve RUNNING and re-raise the original
  execution exception;
- `lost=false` -> preserve RUNNING and re-raise the original execution
  exception;
- `lost=true` -> reread the Task after the awaited observation;
- only if the Task is still RUNNING with the same incarnation does Supervisor
  record existing `adapter.lost` evidence and call Runtime Core `fail_task()`.

The original provider exception is still re-raised to the immediate caller even
when durable failure closure succeeds.

## Cancellation race

The post-observation reread is mandatory.

If a concurrent operator cancellation changes the Task to CANCELLING or
CANCELLED while `observe_task()` is in flight, the loss result must not race
that newer lifecycle transition into FAILED.

Cancellation therefore wins over a stale loss observation.

## Codex terminal evidence

Codex already marks a non-zero terminal subprocess exit as lost unless
cancellation was requested.

This slice additionally marks a zero-exit subprocess as lost when its completed
JSONL cannot produce a valid Codex execution result, for example:

- no `turn.completed`;
- no final `agent_message`;
- invalid terminal protocol output.

This marking occurs only after the subprocess is known to have exited.
Execution timeout remains UNKNOWN because the subprocess is still registered and
may still be alive.

Cancellation-requested process termination is not reclassified as loss.

## Acceptance

- confirmed post-dispatch `lost=true` closes RUNNING -> FAILED immediately;
- original execution exception is still visible to the caller;
- FAILED closure releases active ResourceClaims and liveliness leases through
  existing Runtime Core terminal logic;
- `lost=false` preserves RUNNING;
- adapter observation failure preserves RUNNING and the original exception;
- TimeoutError preserves existing UNKNOWN behavior and does not trigger the new
  observation path;
- concurrent cancellation observed during the loss probe prevents failure
  closure;
- terminal Codex protocol failure becomes `lost=true`;
- Supervisor + Codex integration closes such a terminal protocol failure to
  FAILED;
- restart reconstruction retains the terminal failure/evidence/release state;
- full suite and independent OMP audit are green.

## Explicitly deferred

- automatic resolution of timeout/UNKNOWN external effects;
- blind retries;
- provider-specific retry policy;
- converting generic exceptions directly into failure without observed evidence;
- background lease-reconciliation daemon;
- distributed execution recovery.
