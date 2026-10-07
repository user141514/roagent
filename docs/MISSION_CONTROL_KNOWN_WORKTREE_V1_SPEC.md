# Mission Control Known Worktree Reuse — Phase 27

Status: implementation slice

## Problem

Runnable Task provisioning requires an absolute local worktree path.

That boundary is correct: Runtime Core must receive a physical absolute locator
before it can canonicalize identity and accept exclusive ownership.

The remaining usability problem is repeated manual transcription. Once RoAgent
has already provisioned work in a local worktree, that canonical locator is
durably present in Runtime Core's `resources` table, but Mission Control offers
no supported way to reuse it.

A browser-native directory picker is not a valid substitute here. Chromium's
File System Access API exposes an opaque directory handle/name, not a trusted
absolute Windows filesystem locator suitable for Runtime Core's ownership
contract.

## Authority boundary

This slice exposes only Runtime Core's existing durable worktree resource
projection.

It does not:

- browse the host filesystem;
- infer a path in the browser;
- create or claim a Resource by selecting an option;
- alter worktree canonicalization;
- bypass exclusive ResourceClaim acceptance;
- add a generic Resource administration workspace.

Final Task provisioning still submits an absolute worktree locator through the
existing `provision_task` command. Runtime Core remains responsible for
canonical resource reuse and claim acceptance.

## Known worktree projection

Runtime Core exposes `list_known_worktrees()`.

The projection is restricted to:

- `resource.kind == "worktree"`;
- locators that normalize to an absolute local worktree path.

Legacy relative worktree resources and non-worktree resources are excluded.

Each projected item contains:

- `resource_id`;
- canonical absolute `locator`;
- `created_at`;
- `last_used_at`, derived from the most recent ResourceClaim acquisition or
  creation time when never claimed;
- `active_task_id`, when one unreleased claim currently owns the resource.

Results are ordered by most recent use.

The projection is read-only.

## Transport surfaces

Thin read-only adapters expose the same projection:

- FastAPI: `GET /worktrees`;
- CLI: `roagent resource worktrees`;
- generated OpenAPI/TypeScript client: `KnownWorktreeView[]`.

No Resource mutation API changes.

## Mission Control

Task provisioning keeps the editable absolute path input.

When Runtime has known worktrees, Mission Control additionally shows:

`已知工作区 / Known workspaces`

Behavior:

- known worktrees are presented in Runtime order;
- an entry with `active_task_id != null` is disabled and labelled
  `正在使用 / in use`;
- a free entry can be selected;
- selecting one only copies its Runtime-projected absolute locator into the
  existing Local workspace field;
- the field remains editable so a first-time/new path can still be entered
  manually.

A failure to load the optional known-worktree shortcut must not block core
inventory or Task provisioning.

## Ownership semantics

The UI's disabled state is advisory presentation only.

Even for a candidate shown as free, Runtime Core performs the final
canonical-identity and claim check when Task provisioning executes.

If another client acquires the worktree before submission, provisioning must
still fail according to the existing ResourceConflict rules.

Conversely, selecting a free historical worktree does not create a duplicate
Resource. Existing `provision_task` canonical reuse must return the same
`resource_id`.

## Acceptance

- Runtime tests exclude non-worktree and relative legacy locators;
- Runtime projection reports active owner and released history correctly;
- worktrees order by most recent claim;
- API and CLI expose the same read-only projection;
- generated client contains `KnownWorktreeView[]`;
- production Mission Control displays one active and one free known worktree;
- active entry is disabled;
- free entry selection copies the canonical absolute locator into Local workspace;
- provisioning from that selected locator reuses the historical `resource_id`;
- full tests/static gates are green;
- independent read-only OMP audit reports PASS / ON_PLAN.

## Explicitly deferred

- native OS directory picker;
- Electron/Tauri filesystem APIs;
- arbitrary filesystem browsing;
- generic Resource CRUD UI;
- deleting/renaming remembered worktrees;
- pin/favorite semantics;
- remote/distributed worktrees.
