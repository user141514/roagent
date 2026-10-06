# Checkpoint B Audit Status

## Scope

Runtime V1 Phase 3 failure and liveliness semantics through commit `563e0cc48869c8df018455acec8c352e40f749f3`.

## Candidate capabilities

- restart-safe two-phase Task cancellation,
- durable liveliness lease bound to holder + process incarnation,
- explicit adapter loss observation after lease expiry,
- evidence-gated `running -> failed`,
- transactional ResourceClaim + lease release on terminal transitions,
- UNKNOWN external-effect fencing for start/cancel timeout or transport loss.

## Local evidence before audit

- `uv run pytest tests/runtime_core` -> 35 passed
- `uv run ruff check src tests` -> all checks passed
- `git diff --check` -> clean

## Independent Orca code / architecture audit

Verdict: **PASS**

The reviewer independently read the Phase 3 diff and authoritative specs, re-ran the runtime suite and ruff, and exercised adversarial probes for:

- illegal lifecycle exits,
- cross-Task evidence reuse,
- crash windows between loss observation and terminal failure,
- rollback after forced event-insert failure,
- expired-lease resurrection,
- concurrent start/claim races.

No correctness blocker was found.

Non-blocking risks retained for later work:

- cancellation transport timeout can conservatively leave a Task in `cancelling` with ownership held until reconciliation exists,
- replay of some already-terminal failure paths can surface a conservative UNKNOWN rather than a friendlier terminal replay,
- lease-expiry enforcement currently enters through Supervisor; this is safe because expiry itself is not authoritative terminal evidence.

## Independent Orca plan-drift audit

Verdict: **ON_PLAN**

The reviewer found no V2 leakage, speculative adapter API, duplicate truth source, extra workflow state machine, or distributed-system dependency. Phase 3 remains the smallest path from the accepted kernel to explicit cancellation, liveness, process-loss, and UNKNOWN-effect semantics.

No deletion or deferral is required before Phase 4.

## Gate

Checkpoint B is **ACCEPTED**.

Phase 4 minimal operator surfaces are unblocked. FastAPI remains an adapter only; polished Mission Control UI remains deferred until the runtime/operator contract is stable.
