# Mission Control Selected Task Convergence — Phase 23

Status: implementation slice

## Problem

Phase 19 made a Task started from the current Mission Control page observable
while its long `POST /run` request remained in flight.

That did not cover another normal operator path:

- a browser refresh/reopen while a Task is already RUNNING or CANCELLING;
- a Task started, cancelled, reconciled or completed by another client.

Before this slice, selecting such a Task performed one authoritative read and
then stopped. The page could therefore remain indefinitely stale even though
Runtime Core had moved to a newer lifecycle state.

## Authority boundary

This slice is presentation-only.

Runtime Core remains the sole authority for:

- Task lifecycle;
- incarnation;
- result;
- feedback;
- terminal evidence;
- ResourceClaim ownership.

Mission Control only performs bounded periodic reads of the already-supported
Task projections.

No lifecycle inference, mutation, background execution owner, durable browser
state, WebSocket/SSE transport or scheduler is introduced.

## Selected Task monitor

When the Tasks workspace has one selected non-terminal Task and the current page
does not own an in-flight Run or Cancel request, Mission Control starts a
low-frequency authoritative monitor.

The monitor:

1. performs bounded `GET /tasks/{task_id}` observations through the existing
   per-Task request-generation coordinator;
2. commits only generation-admitted snapshots;
3. continues through PENDING, RUNNING and CANCELLING;
4. treats transient read errors as observation failures only and retries later;
5. stops when the selection/effect is no longer current;
6. stops after the authoritative Task becomes SUCCEEDED, FAILED or CANCELLED.

The monitor never creates or retries an execution.

## Local-operation boundary

The monitor is disabled while the same page owns an in-flight Run or Cancel
request.

Those paths retain their Phase 19 specialized request-aware observer.

This prevents two independent local observers from competing for the same
operator action while still allowing a freshly opened page to observe an
execution it did not start.

## Terminal convergence

When an authoritative terminal snapshot is committed for the selected Task,
Mission Control refreshes the existing durable terminal detail surfaces:

- feedback;
- terminal evidence;
- worktree detail.

Terminal Task state remains the source for deciding that active worktree detail
must be cleared.

All detail requests keep their independent selected-Task generation gates.

## Selection safety

Selection/effect cleanup invalidates the monitor through a local
`shouldContinue` predicate.

A delayed response after the operator navigates to another Task must not commit
through the selected Task monitor.

The underlying Task snapshot coordinator remains the stale-response admission
gate.

## Polling bounds

Default monitor cadence:

- poll interval: 1500 ms;
- individual observation timeout: 1500 ms.

A hung read therefore cannot permanently hold the selected Task observer.

No server push is introduced in this slice.

## Acceptance

- monitor test proves external PENDING -> RUNNING -> SUCCEEDED convergence;
- transient read failure is reported as observation failure and retried;
- selection/effect stop prevents a delayed response from committing;
- current-page Run/Cancel still use the Phase 19 request-aware path;
- real browser page observes external-client PENDING -> RUNNING without clicking
  Run;
- a fresh browser page opened while the Task is already RUNNING reconstructs the
  active state;
- external-client Cancel causes that fresh page to converge to CANCELLED;
- terminal evidence becomes visible and active worktree becomes null;
- full frontend/Python/static gates remain green;
- independent read-only OMP audit reports PASS / ON_PLAN.

## Explicitly deferred

- WebSocket/SSE Task push;
- global background polling of every Task;
- service-worker/browser background ownership;
- notification delivery;
- workflow/DAG progress;
- remote/distributed synchronization.
