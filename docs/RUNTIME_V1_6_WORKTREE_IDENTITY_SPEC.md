# Runtime V1.6 Canonical Worktree Ownership Specification

Status: post-V1.5 ownership-correctness slice
Base: accepted V1.5 pre-dispatch failure semantics at Checkpoint J

## Objective

Preserve exclusive worktree ownership even when the same physical directory is
represented by different locator strings.

Current SQLite uniqueness on `resources(kind, locator)` protects exact string
identity only. On local filesystems, aliases such as:

```text
C:\repo\worktree
C:/repo/worktree
C:/repo/worktree/.
```

may resolve to the same physical directory while remaining different SQLite
strings.

That allows two distinct Resource rows and therefore two active claims against
one real worktree.

## Claim

For `kind="worktree"`, Runtime Core must treat canonical local filesystem
identity as part of the exclusive-ownership gate.

The fix belongs at claim acceptance, not in UI, FastAPI, Supervisor or adapter.

## Model

Resource rows keep their existing stable logical identity:

- `resource_id`
- `kind`
- `locator`

V1.6 does **not** merge or rewrite Resource rows.

When Runtime Core evaluates a new worktree claim, it computes a canonical local
identity for:

1. the requested Resource locator;
2. every currently active worktree claim.

Canonicalization is local-platform filesystem normalization:

- trim surrounding whitespace;
- expand `~`;
- require an absolute local path for newly accepted worktree ownership;
- apply local-platform lexical path normalization;
- apply platform case normalization;
- when the path exists, resolve the existing path to absorb supported
  symlink/junction aliases.

A missing final path remains a lexical identity and does not become an
existence requirement.

Relative worktree locators are not stable ownership identities because their
physical meaning depends on process CWD. Therefore:

- a new claim against a relative worktree locator is rejected;
- if an already-active legacy claim refers to a relative worktree locator,
  Runtime Core treats that physical identity as unknown and conservatively
  rejects any new worktree claim until the legacy claim is released.

This preserves restart safety without inventing a historical CWD or migrating
old Resource rows.

The canonical identity is an in-memory acceptance key only. It is not a new
persistent truth source.

## Invariants

1. One physical worktree may have at most one active ResourceClaim.
2. Exact `resource_id` exclusivity remains unchanged.
3. A Task may still have at most one active worktree claim.
4. Claim acceptance and alias-conflict detection happen inside the same
   Runtime Core write transaction.
5. Existing duplicate/alias Resource rows may remain persisted but cannot be
   simultaneously claimed.
6. Non-worktree Resource kinds retain their current exact Resource identity
   semantics.
7. Runtime Core is the only authority that computes and accepts physical
   worktree ownership.
8. FastAPI, CLI, UI and adapters do not canonicalize worktree identity
   independently.
9. Canonicalization never requires the final path to exist; missing-path
   execution remains adapter preflight responsibility.
10. No database schema migration is required.

## Canonicalization boundary

Add a private Runtime Core helper for worktree ownership identity.

It must not be exposed as a public product identifier.

The helper must be deterministic within one local runtime host and support:

- absolute-path validation,
- local-platform separator aliases,
- `.` and `..` lexical normalization,
- platform case normalization,
- existing symlink/junction resolution when the local platform can resolve it.

The helper must not require the final path to exist.

## Claim behavior

During `claim_resource` for a worktree Resource:

1. validate Resource and Task as today;
2. validate Task is pending;
3. validate Task has no other active worktree claim;
4. reject the requested Resource if its expanded locator is not absolute;
5. compute requested canonical worktree identity;
6. read all active claims for worktree Resources inside the same transaction;
7. if an active legacy worktree claim has a relative locator, reject the new
   claim because disjoint physical ownership cannot be proven;
8. otherwise compute each claimed locator's canonical identity;
9. reject if any active claim has the same canonical identity, even when the
   `resource_id` differs;
10. otherwise perform the existing exact ResourceClaim insertion.

Conflict returns `ResourceConflictError`.

## Acceptance

1. Two Resource rows whose locators resolve to the same directory cannot be
   actively claimed by two Tasks.
2. Alias conflict has no side effects on events or claims.
3. Separator and `.` aliases are covered.
4. New relative worktree locators cannot be claimed.
5. A legacy active relative worktree claim conservatively blocks new worktree
   claims across restart/CWD changes.
6. Distinct physical worktrees remain independently claimable.
7. Exact same Resource conflict remains unchanged.
8. One Task/two-worktree conflict remains unchanged.
9. Restart preserves the ownership result because absolute active claims are
   recomputed canonically and relative legacy claims are treated as unknown.
10. Existing resource-claim tests stay green.
11. Full Python tests, Ruff and `git diff --check` pass.
12. Independent OMP audit returns PASS / ON_PLAN before Checkpoint K.

## Deferred

- persistent canonical locator columns;
- Resource-row deduplication or migration;
- cross-host/remote worktree identity;
- inode/file-id based ownership;
- task provisioning;
- pending Task abandonment;
- Electron/native folder selection.
