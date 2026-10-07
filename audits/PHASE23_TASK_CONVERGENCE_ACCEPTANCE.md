# Phase 23 Selected Task Convergence Acceptance

Status: implementation complete, pending Checkpoint T acceptance

Date: 2026-10-07  
Branch: `feat/mission-control-bilingual-v2`  
Authority: `docs/MISSION_CONTROL_TASK_CONVERGENCE_V1_SPEC.md`

## Problem reproduced

Mission Control previously observed Task lifecycle continuously only when the
current page itself started the long Run request.

A selected Task loaded after browser refresh/reopen, or controlled by another
client, received one initial Task read but no ongoing authoritative convergence.
The page could remain stale while Runtime Core moved through RUNNING,
CANCELLING or a terminal state.

## Implementation

`frontend/src/task-execution.ts` now provides a presentation-only
`monitorTaskProjection()` helper.

The monitor:

- repeatedly fetches the selected Task through a bounded read;
- commits snapshots only while its selection/effect remains current;
- retries after transient observation failure;
- stops on SUCCEEDED, FAILED or CANCELLED;
- does not create, retry, cancel, reconcile or otherwise mutate execution.

Mission Control starts this monitor only when:

- the Tasks workspace is active;
- one Task is selected;
- that Task is non-terminal;
- this page does not already own an in-flight Run or Cancel request.

The existing Phase 19 request-aware observer remains responsible for mutations
originated from this page.

## Concurrency and selection boundaries

Task snapshots continue through the existing per-Task generation coordinator.

Terminal-detail reads retain their independent selected-Task generation gates.

If selection/effect cleanup occurs while a fetch is outstanding, the monitor
checks `shouldContinue()` again before committing the returned snapshot.

Each read is timeout bounded.

## Frontend regression tests

The Phase 23 monitor tests cover:

1. external lifecycle convergence PENDING -> RUNNING -> SUCCEEDED;
2. transient authoritative-read failure followed by successful retry;
3. selection/effect stop while a read is in flight prevents a delayed commit.

Combined frontend test result before live acceptance:

**22 passed**.

## Cross-client real-browser acceptance

Disposable Runtime:

`C:\Users\Administrator\AppData\Local\Temp\roagent-phase23-live-refresh.sqlite3`

Runtime URL:

`http://127.0.0.1:8018/`

Task:

`task_54de0694aab74d10815dd393e2272b50`

The Runtime used a deliberately slow cancelable adapter.

### Browser page A — external Run

Page A selected the PENDING Task but did not click Run.

An external HTTP client invoked:

`POST /tasks/<id>/run`

Runtime API moved to:

`RUNNING`

Without any browser mutation, page A automatically converged to:

- inventory row: Running;
- selected Task: Running;
- non-null incarnation;
- active worktree binding;
- Cancel action visible.

This proves the generic selected Task monitor observes external-client lifecycle
changes.

### Fresh browser page B — external Cancel

Page A was closed.

A completely fresh page B opened Mission Control while the Task was already
RUNNING and selected that Task.

The fresh page reconstructed:

- Running state;
- execution incarnation;
- active worktree;
- Cancel action.

Page B still did not mutate the Task.

An external HTTP client invoked:

`POST /tasks/<id>/cancel`

Runtime API committed:

- Task state: CANCELLED;
- evidence:
  - classification: observed;
  - source: agent-adapter;
  - kind: adapter.cancelled;
  - value: `{"cancelled": true}`;
- active worktree claim released.

After the next bounded monitor read, page B automatically converged to:

- inventory row: Cancelled;
- selected Task: Cancelled;
- terminal evidence explanation:
  `Agent adapter 已确认取消执行 / The Agent adapter confirmed cancellation.`;
- exact `adapter.cancelled` kind/source/time/value;
- no active worktree binding.

The page had no local Run or Cancel promise to drive this update.

## Static/full gates before Checkpoint T

Before documentation freeze:

- `npm --prefix frontend test` — **22 passed**
- `npm --prefix frontend run typecheck` — PASS
- `npm --prefix frontend run build` — PASS
- `uv run pytest -q` — **205 passed**
- `uv run ruff check .` — PASS
- `git diff --check` — PASS

Final gates are rerun immediately before Checkpoint T.

## Scope

No Runtime Core transition changed.
No FastAPI route changed.
No OpenAPI/generated-client contract changed.
No execution mutation was added.
No WebSocket/SSE transport was introduced.
No global all-Task polling was introduced.
No Electron/Tauri/native scope entered this slice.
