# Mission Control Live Execution Observability — Phase 19

Status: implementation slice

## Problem

The supported `POST /tasks/{task_id}/run` route intentionally awaits the complete
provider execution before returning.

Runtime Core, however, commits `PENDING -> RUNNING` synchronously before the
provider effect begins.

Before this slice, Mission Control awaited the long POST response without
rereading the authoritative Task. The selected Task therefore remained visually
`PENDING` while Runtime Core was already `RUNNING`, which made the existing
Cancel control unreachable from the same page during a long execution.

## Authority boundary

No backend execution semantics change.

Runtime Core remains the sole Task lifecycle authority.

The long `POST /run` request represents the provider execution request, not a
second Task-state authority. Mission Control observes live execution through
`GET /tasks/{task_id}` and uses the final authoritative GET after the long
request settles.

The response body of the long POST is not accepted as the final Task projection.

## Execution observation

When the operator clicks Run:

1. synchronously acquire a per-Task UI operation lock so duplicate Run cannot
   escape through the React render window;
2. start the existing long `POST /run` request;
3. concurrently poll authoritative `GET /tasks/{task_id}` for the startup
   transition;
4. commit observed Task snapshots to the inventory row and, only when the same
   Task remains selected, to the selected Task panel;
5. stop startup polling once the Task leaves PENDING;
6. keep the long request alive without blocking normal React interaction;
7. after the long request settles, perform one final authoritative GET and
   commit that projection.

A transient observation failure does not start or retry another execution.

## Cancellation interaction

Once Runtime Core reports RUNNING, Mission Control immediately renders the
existing Cancel control even while `POST /run` is still in flight.

Cancel has its own synchronous per-Task UI operation lock so rapid duplicate
clicks cannot issue duplicate cancellation requests.

If provider termination causes the long `POST /run` transport request to end
with an error while Runtime Core reports CANCELLING or CANCELLED, the
authoritative lifecycle state wins. The stale request error must not overwrite
or regress the Task projection.

## Projection freshness and selection isolation

All Task projections share one request-order coordinator.

- each single-Task observation receives a per-Task generation ticket;
- Task mutations invalidate older tickets before the external request begins;
- successful mutation responses commit with a newer authoritative generation;
- Task inventory responses carry a request ticket and merge without overwriting
  any Task that already has a newer single-Task or mutation projection.

Therefore an old RUNNING GET cannot overwrite a newer CANCELLED mutation.

Background observation of Task A may update Task A in the inventory but must not
replace the selected panel if the operator has moved to Task B.

Worktree detail uses an independent latest-request/selection gate. A response may
commit only when both its generation is current and the same Task is still
selected.

## Bounded observation

Every startup Task GET is raced against:

- settlement of the long Run request, and
- a bounded observation timeout.

A hung startup GET therefore cannot block the final authoritative reread.

The final authoritative GET is also bounded. If it cannot complete, the UI
operation exits with an observation error and releases its local duplicate-click
lock rather than hanging indefinitely.

Timed-out background promises cannot overwrite newer mutation projections because
the Task generation coordinator rejects stale commits.

## Acceptance

- frontend tests prove RUNNING is committed before the long run promise settles;
- frontend tests prove authoritative CANCELLED state wins over a run-request
  error;
- frontend tests prove stale Task GET and inventory responses cannot overwrite a
  newer cancellation snapshot;
- frontend tests prove worktree responses are rejected after selected Task
  changes;
- frontend tests prove a hung startup observation is preempted by Run settlement
  and the final reread is timeout-bounded;
- synchronous operation-lock tests reject duplicate acquisition before an async
  boundary;
- typecheck/build/full Python/Ruff/diff gates remain green;
- a real built Mission Control against a disposable slow/cancelable adapter
  shows RUNNING and exposes Cancel while the long run request is still in
  flight;
- clicking Cancel produces authoritative
  RUNNING -> CANCELLING -> CANCELLED transitions;
- final UI state is CANCELLED with the worktree claim released;
- no Runtime Core, FastAPI route, OpenAPI contract or generated client changes
  are introduced.

## Explicitly deferred

- changing `POST /run` to an asynchronous job API;
- streaming provider stdout/stderr into Mission Control;
- WebSocket/SSE push transport;
- generalized workflow progress;
- Electron/Tauri/native packaging.
