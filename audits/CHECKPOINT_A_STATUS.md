# Checkpoint A Audit Status

## Scope

Runtime V1 first restart-safe vertical slice through `FakeAgentAdapter`.

## First independent Orca code audit

Verdict: **BLOCK**

Blocking findings:

1. Restart after adapter side effect could call the adapter again and duplicate an external effect.
2. Public observation recording allowed callers to self-label evidence as `observed`, and Task success accepted a separately supplied result.
3. A Task could start without an accepted worktree ResourceClaim.
4. Runtime Core exposed the underlying SQLite store/connection, creating a bypass around command/event/receipt rules.
5. Transaction rollback after a post-mutation event or receipt failure was not proven.
6. Restart reconstruction was only partially asserted.

## First independent Orca plan-drift audit

Verdict: **DRIFTED**

Primary findings:

- unreleased schema migration compatibility was premature,
- Python was unnecessarily narrowed to 3.14 rather than the planned 3.13+,
- external execution needed durable `incarnation_id`,
- ResourceClaim mode/spec wording and Phase 2 cancellation wording did not match actual V1 scope,
- the remaining adapter methods should stay deferred until Phase 3.

## Corrective changes

The candidate now:

- records a durable `incarnation_id` before adapter dispatch,
- treats a replayed RUNNING execution as external-effect UNKNOWN and refuses to dispatch the adapter again,
- requires an active worktree claim before `pending -> running`,
- permits worktree claims only while the Task is PENDING,
- exposes a public reported-observation path only; adapter result evidence is an internal Supervisor/Runtime path,
- binds completion evidence to Task + incarnation + fixed `agent-adapter / adapter.result` provenance,
- derives the persisted Task result from the accepted observation value,
- hides the SQLite connection behind Runtime Core / store read methods,
- proves rollback when event or receipt insertion fails after a state mutation,
- uses a single unreleased initial schema instead of speculative compatibility migrations,
- restores the project baseline to Python >=3.13,
- proves the full durable database projection is unchanged by restart,
- proves a terminal Task cannot be restarted with a new command id.

## Local evidence before re-audit

- `uv run pytest tests/runtime_core` → 15 passed
- `uv run ruff check src tests` → all checks passed

## Second independent Orca audit

Candidate reviewed: `a1fcb37c6c9f0977ab9f3fcdcb349ede47fd137b`.

- Code / architecture verdict: **PASS**
- Plan-drift verdict: **ON_PLAN**

The re-audit independently verified external-effect replay fencing, incarnation-bound evidence, worktree-claim enforcement, private persistence, transaction rollback, complete restart reconstruction, and terminal-task restart rejection. It found no new correctness or scope findings.

## Gate

Checkpoint A is **ACCEPTED**. Phase 3 is now unblocked. Raw auditor transcripts remain local under ignored `audits/results/`.
