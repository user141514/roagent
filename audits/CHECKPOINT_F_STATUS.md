# Checkpoint F — V1.1 Recovery Acceptance Status

## Scope

Audit the post-V1 stranded-execution reconciliation slice defined by
`docs/RUNTIME_V1_1_RECOVERY_SPEC.md`.

Candidate branch: `feat/unknown-reconciliation-v1`

Candidate code through:

- `bb94fd3` — recovery specification and Phase 9 plan,
- `c3f6311` — Runtime Core stranded-execution reconciliation,
- `b7b3916` — CLI/FastAPI/OpenAPI reconciliation surfaces,
- `5aa3d9a` — Runtime Inspector recovery control and live browser smoke evidence.

## Local executable evidence

Before independent review:

- `uv run pytest -q` -> **105 passed**,
- `uv run ruff check .` -> clean,
- `npm --prefix frontend run typecheck` -> passed,
- `npm --prefix frontend run build` -> passed,
- `git diff --check` -> clean.

Live browser operator-path evidence is recorded in
`audits/RECOVERY_OPERATOR_SMOKE.md`.

## Independent OMP audit

Orca Run: `run_a4f5a0f74062`  
Task: `task_c07fa22981cf`  
Accepted Dispatch: `ctx_c0d4037bd5c6`  
Reviewer provider: **OMP**

An initial OMP launch attempt (`ctx_3b25ad0dcd41`) failed during
`dispatch_input` with `agent_prompt_stalled` before audit execution. It was
not treated as evidence and was not replaced by another provider. Orca's
`retry-of` path launched the accepted OMP dispatch above.

### Verdict

**PASS / ON_PLAN**

The independent reviewer found no correctness blocker.

It specifically confirmed:

- exact active `incarnation_id` is required for reconciliation,
- explicit external-quiescence attestation is required,
- Runtime Core derives only `running -> failed` or
  `cancelling -> cancelled`,
- reconciliation cannot fabricate `succeeded`,
- operator evidence is incarnation-bound,
- terminal Task state plus ResourceClaim and liveliness-lease release are
  committed through the Runtime Core SQLite transaction,
- duplicate command replay remains fenced by the existing command ledger,
- CLI, FastAPI, OpenAPI, and Runtime Inspector remain thin request surfaces,
- direct terminal-evidence routes remain absent,
- the browser submits the displayed incarnation only after deliberate
  confirmation and refreshes authoritative Task state from the API,
- the diff remains confined to the V1.1 recovery vertical slice.

The reviewer independently re-ran:

- targeted recovery/API/CLI checks: **20 passed**,
- full Python suite: **105 passed**,
- ruff: clean,
- strict TypeScript typecheck: passed,
- Vite production build: passed,
- `git diff --check`: clean.

## Non-blocking risk

The recovery command deliberately trusts an operator attestation that the
external effect is quiescent. It does not automatically prove that a provider
process is gone. This is an explicit V1.1 trust boundary in the recovery spec,
not an implementation defect.

Automatic provider-specific reconciliation, stronger process-tree cleanup and
remote/distributed recovery remain deferred.

## Gate

Checkpoint F is **ACCEPTED: PASS / ON_PLAN**.

The stranded-execution recovery vertical slice is complete at its stated
boundary.
