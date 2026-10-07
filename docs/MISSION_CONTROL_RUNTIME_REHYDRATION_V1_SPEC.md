# Mission Control Runtime Reconnect Rehydration — Phase 25

Status: implementation slice

## Problem

Phase 24 made Runtime transport health converge in-session, but the data surface
still had a reconnect gap.

If Mission Control loaded while the Runtime was unavailable, its initial
inventory reads could fail. When the Runtime later recovered, health would
correctly return to Ready while Goals, Tasks, Artifacts, Channels and Agent
inventory could remain empty/stale until an unrelated user action happened to
refresh them.

The same gap affected selected Goal/Artifact/Channel detail after a reconnect.

## Authority boundary

This slice performs bounded read-only rehydration after transport recovery.

Runtime Core remains the sole authority for every durable product object and
lifecycle transition.

Mission Control does not infer or reconstruct data locally, does not write
durable state, does not retry execution, and does not create a continuous
global polling loop.

## Reconnect trigger

Rehydration is keyed to the shared browser health state.

It runs only when health enters `ready`:

- initial page startup once the Runtime becomes reachable;
- later `unavailable -> ready` recovery.

Repeated successful health ticks while the state remains `ready` do not retrigger
full inventory refresh.

## Inventory rehydration

`rehydrateRuntimeInventory()` performs a short bounded retry sequence.

Defaults:

- max attempts: 3;
- retry delay: 250 ms.

Each attempt calls the existing authoritative inventory refresh for:

- Agents;
- Goals;
- Tasks;
- Artifacts;
- Topics.

The helper returns success/failure only. It does not own or cache Runtime data.

React cleanup stops future retries.

## Selected detail rehydration

After inventory rehydration succeeds, Mission Control performs at most one
re-read of the currently visible selected detail for workspaces that otherwise
have no live selected-object monitor:

- selected Goal -> Goal + bound Tasks;
- selected Artifact -> Artifact;
- task-scoped Artifact view -> Task Artifacts;
- selected Channel -> Topic + subscriptions + retained/deadline detail.

Selected Task is intentionally excluded because Phase 23 already owns bounded
selected-Task convergence.

Events remain an explicit diagnostic refresh surface and are not silently
polled.

## Error semantics

A failed inventory attempt remains an observation/read failure only.

The helper retries up to its bounded attempt count. It never:

- starts/restarts Runtime;
- mutates lifecycle;
- retries execution;
- creates an Agent/Task/Goal/Artifact/Topic;
- hides Runtime health state.

Health and data rehydration remain separate presentation concerns.

## Acceptance

- unit test proves transient inventory failure is retried and later succeeds;
- cleanup stops the retry sequence before another attempt;
- repeated failure stops after the configured max attempts;
- initial Ready and reconnect Ready each trigger bounded rehydration;
- persistent Ready health ticks do not create continuous full-inventory polling;
- real browser page starts with zero Goals;
- Runtime stops while page remains open;
- an offline CLI writes a new Goal into the same SQLite database;
- same Runtime origin restarts;
- without page reload, Existing Goals automatically changes 0 -> 1;
- selected Goal detail starts with zero bound Tasks;
- Runtime stops again while that Goal remains selected;
- offline CLI creates and binds a Task to that Goal;
- same origin restarts;
- without page reload, Bound Tasks automatically changes 0 -> 1;
- full frontend/Python/static gates remain green;
- independent read-only OMP audit reports PASS / ON_PLAN.

## Explicitly deferred

- continuous inventory polling while Runtime remains healthy;
- global refresh of every selected/hidden workspace detail;
- Events auto-refresh;
- WebSocket/SSE invalidation;
- service-worker/background browser ownership;
- Runtime restart/repair from the browser;
- remote/distributed cache synchronization.
