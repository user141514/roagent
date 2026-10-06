# Checkpoint J — V1.5 Pre-dispatch Failure Acceptance Status

## Scope

Accept the proven pre-dispatch execution failure semantics defined by:

- `docs/RUNTIME_V1_5_PREDISPATCH_FAILURE_SPEC.md`
- Phase 13 in `docs/IMPLEMENTATION_PLAN.md`

Candidate branch: `feat/predispatch-failure-v1`

## Delivered boundary

V1.5 adds one conservative cross-provider signal:

`AdapterStartRejected`

It means the adapter proved that no external start effect was dispatched.

The accepted flow is:

```text
AdapterStartRejected
  -> Runtime Core observed adapter.start_rejected evidence
  -> Runtime Core fail_task
  -> RUNNING -> FAILED
  -> release active ResourceClaims + liveliness leases
  -> re-raise original rejection to operator
```

Timeout, transport loss, duplicate process identity, unknown process registry
state and generic adapter exceptions remain outside this deterministic failure
path.

## Coordinator evidence

Before independent audit:

- targeted predispatch/UNKNOWN/process-loss/Codex checks: **20 passed**;
- full Python suite: **144 passed**;
- Ruff: clean;
- strict TypeScript typecheck: passed;
- Vite production build: passed;
- `git diff --check`: clean.

After the reviewer identified a non-blocking test-coverage gap, two additional
attack tests were added:

1. wrong-incarnation `adapter.start_rejected` cannot be recorded;
2. malformed observed start-rejected evidence with
   `external_effect_started=true` cannot fail the Task.

Post-closure evidence:

- targeted execution boundary checks: **22 passed**;
- full Python suite: **146 passed**;
- Ruff: clean;
- strict TypeScript typecheck: passed;
- Vite production build: passed;
- `git diff --check`: clean.

No production logic changed after the independent review; the follow-up commit
only strengthened the explicit acceptance tests.

## Independent OMP audit

Run: `run_dbc1068b932c`

Task: `task_0299f5fe42ab`

Dispatch: `ctx_2a508ce63c72`

Reviewer provider: **OMP**

Verdict: **PASS / ON_PLAN**

Blocking findings: **none**.

The reviewer independently confirmed:

1. Runtime Core alone admits incarnation-bound observed
   `adapter.start_rejected` evidence;
2. accepted deterministic failure atomically fails the Task and releases claims
   and leases;
3. Supervisor catches only `AdapterStartRejected` and re-raises it;
4. timeout/UNKNOWN paths remain ownership-preserving and non-retrying;
5. generic adapter failures are not automatically converted to deterministic
   failure;
6. duplicate Codex process identity is not classified as pre-dispatch rejection;
7. unknown Codex process registry state remains conservative;
8. Codex maps only validations proven before subprocess creation;
9. Runtime Core has no provider-specific exception dependency.

Reviewer non-blocking risk:

- explicit malformed-value and wrong-incarnation tests were absent.

That risk was closed immediately after review with test-only commit
`4843c60`; the final full suite increased from 144 to 146 passing tests.

## Gate

Checkpoint J is **ACCEPTED: PASS / ON_PLAN**.

RoAgent V1.5 proven pre-dispatch failure semantics are complete at the stated
boundary.
