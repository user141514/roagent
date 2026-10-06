# Checkpoint K — V1.6 Canonical Worktree Ownership Acceptance Status

## Scope

Accept canonical local worktree ownership semantics defined by:

- `docs/RUNTIME_V1_6_WORKTREE_IDENTITY_SPEC.md`
- Phase 14 in `docs/IMPLEMENTATION_PLAN.md`

Candidate branch: `feat/worktree-resource-identity-v1`

## Delivered boundary

V1.6 preserves logical Resource rows but strengthens claim acceptance for
`kind="worktree"`.

Runtime Core now:

- computes a private canonical local ownership identity;
- rejects new relative worktree claims because they are CWD-dependent;
- treats already-active legacy relative worktree claims as identity-unknown and
  conservatively blocks new worktree claims until release;
- resolves existing path aliases when the local platform can do so;
- applies local separator/case/lexical normalization;
- compares every active worktree claim inside the same write transaction before
  inserting a new claim.

No schema migration, Resource-row deduplication, remote identity protocol or
frontend ownership logic was added.

## Initial audit failure

The first independent Checkpoint K audit returned **FAIL / DRIFTED**.

Real blocker:

- a legacy active relative locator could be reinterpreted under a different
  process CWD after restart and allow a second active claim for the original
  physical directory.

Audit/tooling findings also showed:

- one trailing-whitespace line in the new V1.6 specification;
- the user-requested bilingual/art-direction documentation commit was
  orthogonal to the ownership slice;
- the reviewer initially used bare `pytest` / `ruff` instead of the
  repository `uv run` environment.

## Corrections

1. Relative worktree locators are now inadmissible for new claims.
2. Existing active relative worktree claims conservatively block new worktree
   claims rather than being resolved against the current CWD.
3. Explicit regression coverage reproduces the legacy relative claim, closes
   the database, changes CWD, reopens it, and proves the second claim is
   rejected.
4. The V1.6 whitespace finding was removed.
5. The bilingual/art-direction change was split to independent branch
   `feat/bilingual-visual-v1` (commit `a9b8968`) and removed from the V1.6
   branch diff.
6. Re-audit was instructed to use repository-authoritative commands:
   `uv run pytest` and `uv run ruff`.

## Coordinator evidence

After corrections:

- resource-claim tests: **10 passed**;
- full Python suite: **152 passed**;
- Ruff via `uv run`: clean;
- strict TypeScript typecheck: passed;
- Vite production build: passed;
- `git diff --check feat/predispatch-failure-v1...HEAD`: clean.

The final branch-range scope is only:

- `docs/IMPLEMENTATION_PLAN.md`
- `docs/RUNTIME_V1_6_WORKTREE_IDENTITY_SPEC.md`
- `src/roagent/runtime_core/runtime.py`
- `tests/runtime_core/test_resource_claims.py`

## Independent OMP re-audit

Run: `run_8daadf84c00f`

Task: `task_2bc31c5157ed`

Dispatch: `ctx_d2c0a6a83a16`

Reviewer provider: **OMP**

Verdict: **PASS / ON_PLAN**

Blocking findings: **none**.

The reviewer independently confirmed:

1. Runtime Core alone canonicalizes worktree ownership identity;
2. alias scanning and claim insertion share one SQLite `BEGIN IMMEDIATE`
   transaction;
3. the prior legacy-relative/CWD-restart blocker is closed;
4. separator, dot, case and exercised symlink aliases converge to one ownership
   identity;
5. non-worktree Resources retain their prior exact Resource identity behavior;
6. the V1.6 branch contains no bilingual/art-direction UI diff;
7. the bilingual/art-direction requirement remains preserved separately on
   `feat/bilingual-visual-v1`.

Independent executable evidence:

- full Python suite: **152 passed**;
- explicit prior-blocker regression: **1 passed**;
- Ruff via `uv run`: clean;
- strict TypeScript typecheck: passed;
- Vite build: passed;
- branch-range diff check: clean.

## Non-blocking risk

There is no dedicated two-SQLite-connection race test for two simultaneous alias
claims. The current transaction model serializes the alias scan and insertion
under `BEGIN IMMEDIATE`, and the reviewer did not find a correctness gap.

## Gate

Checkpoint K is **ACCEPTED: PASS / ON_PLAN**.

RoAgent V1.6 canonical local worktree ownership is complete at the stated
boundary.
