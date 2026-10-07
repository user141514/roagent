# Phase 27 Known Worktree Reuse Acceptance

Status: implementation complete, pending Checkpoint X acceptance

Date: 2026-10-07
Branch: `feat/mission-control-bilingual-v2`
Authority: `docs/MISSION_CONTROL_KNOWN_WORKTREE_V1_SPEC.md`

## Runtime projection

Focused Runtime tests verify:

- non-worktree Resources are excluded;
- legacy relative worktree locators are excluded;
- absolute worktrees are normalized and projected;
- current `active_task_id` is exposed;
- released historical worktrees remain reusable candidates;
- results are ordered by most recent claim time.

Focused Runtime/API/CLI result before final gates:

**5 passed**

## Read-only adapters

Implemented:

- `RuntimeCore.list_known_worktrees()`;
- `GET /worktrees`;
- `roagent resource worktrees`;
- generated `KnownWorktreeView`.

No Resource or claim mutation surface changed.

## Real browser acceptance

Disposable Runtime:

`http://127.0.0.1:8022/`

Database:

`roagent-phase27-known-worktrees.sqlite3`

Two canonical worktree resources were prepared.

### Worktree A — historical/free

Locator:

`C:\Users\Administrator\AppData\Local\Temp\roagent-phase27-worktree-a`

Resource:

`resource_e97fcfcd2607468b97483e356f4887db`

A PENDING Task had previously claimed it and was then abandoned, releasing the
claim.

### Worktree B — active/in use

Locator:

`C:\Users\Administrator\AppData\Local\Temp\roagent-phase27-worktree-b`

Resource:

`resource_9d6e402822d64caeb22ccc80a6279bb6`

Active owner:

`task_03138749f8e1407ea4cf5e1b231cf7ec`

### CLI/API projection

`roagent resource worktrees` and `GET /worktrees` both showed:

1. worktree B first as most recently used, with its active Task id;
2. worktree A second with `active_task_id=null`.

### Mission Control candidate behavior

The production Task provisioning UI displayed:

- worktree B labelled `正在使用 / in use` and disabled;
- worktree A enabled.

The UI did not perform any filesystem browsing.

Selecting worktree A copied its exact canonical absolute path into the editable
Local workspace input.

### Provisioning reuse

The browser then provisioned:

`Reuse known free workspace`

using the selected worktree A.

Authoritative Task binding after provisioning:

- Task:
  `task_104e520513a440e7899c8e1f796c1596`
- locator:
  `C:\Users\Administrator\AppData\Local\Temp\roagent-phase27-worktree-a`
- Resource:
  `resource_e97fcfcd2607468b97483e356f4887db`

The Resource id is exactly the original historical worktree A Resource id.

Therefore the UI shortcut did not create a second ownership domain; existing
Runtime Core canonical resource reuse remained authoritative.

After provisioning, worktree A immediately became `in use` in the refreshed
candidate inventory.

## Scope

No filesystem picker was added.
No browser path inference was added.
No generic Resource management workspace was added.
No ResourceClaim acceptance rule changed.
No canonicalization rule changed.
No Electron/Tauri/native filesystem capability entered the slice.
