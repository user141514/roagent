# Checkpoint Q Status — Proven Post-Dispatch Execution Failure

Status: **PASS / ON_PLAN**

Date: 2026-10-07  
Branch: `feat/mission-control-bilingual-v2`  
Authority: `docs/RUNTIME_V1_8_POSTDISPATCH_FAILURE_SPEC.md`

## Independent review

Checkpoint Q was executed as an independent **read-only OMP** review through
Orca.

Final verdict:

> **PASS / ON_PLAN**

No correctness blocker or scope drift was found.

## Accepted invariants

- Runtime Core remains the sole FAILED transition authority.
- `AdapterStartRejected` behavior is unchanged.
- dispatch-time `TimeoutError` remains UNKNOWN/RUNNING and does not enter the
  new immediate observation path.
- a generic adapter exception alone is never failure evidence.
- post-dispatch closure requires one trusted adapter observation with
  `lost=true`.
- evidence is still `ObservationClass.OBSERVED / agent-adapter / adapter.lost`
  and is bound to the exact Task incarnation.
- Supervisor rereads Task state/incarnation both before and after the awaited
  observation.
- concurrent CANCELLING/CANCELLED state wins over a stale loss observation.
- observation failure or `lost=false` preserves RUNNING and the original
  provider exception.
- ResourceClaim and liveliness lease release occur only through existing
  `RuntimeCore.fail_task()` terminal behavior.
- no blind execution retry or replay was added.
- Codex non-zero terminal exit keeps its existing loss behavior.
- Codex zero-exit terminal protocol failure becomes lost only after the
  subprocess is known to have exited.
- Codex timeout remains registered/alive/UNKNOWN.
- cancellation-requested Codex termination is not reclassified as loss.

## Regression evidence

The independent reviewer reran the focused Phase 20 suite:

- post-dispatch failure closure;
- timeout/UNKNOWN behavior;
- Codex adapter protocol behavior;
- Codex process-control behavior.

Result: **21 passed**.

Repository-wide gates before review:

- frontend tests — **16 passed**
- frontend typecheck — PASS
- frontend production build — PASS
- Python full suite — **195 passed**
- Ruff — PASS
- `git diff --check` — PASS

## Live acceptance

Recorded in `audits/PHASE20_POSTDISPATCH_FAILURE_ACCEPTANCE.md`.

Two real disposable Tasks were driven through the supported local Runtime:

- raw API Run request preserved HTTP 500/provider failure while durable Runtime
  closed the Task to FAILED;
- real Mission Control Run click converged the selected Task and inventory row
  to FAILED.

Both had:

- incarnation-bound `adapter.lost` evidence;
- released worktree ResourceClaim;
- released liveliness lease.

After the daemon was stopped, reopening the same SQLite reconstructed the same
FAILED state, evidence, and release timestamps.

## Acceptance

Checkpoint Q is accepted as **PASS / ON_PLAN**.

Phase 20 — V1.8 proven post-dispatch execution failure is complete.
