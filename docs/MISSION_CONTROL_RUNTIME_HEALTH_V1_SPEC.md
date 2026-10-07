# Mission Control Runtime Health Convergence — Phase 24

Status: implementation slice

## Problem

Mission Control previously fetched `GET /health` exactly once when the page
mounted.

If the local Runtime daemon later stopped or restarted, the browser could keep
showing the stale startup state indefinitely. In particular, a Runtime that
crashed after page load could remain visibly "Ready" even though no service was
reachable.

The existing launcher startup health gate does not solve this in-session browser
staleness.

## Authority boundary

This slice observes transport/service availability only.

Runtime Core remains the sole authority for:

- Task lifecycle;
- Agent lifecycle;
- Resource ownership;
- Goal, Artifact, Topic, result, feedback and evidence state.

Browser health state never mutates or infers any durable product lifecycle.

No launcher behavior, watchdog behavior, Runtime Core transition, background
system daemon, Windows scheduled task, shell polling process or terminal process
is introduced.

## Browser health monitor

Mission Control owns one in-page health monitor for its own lifespan.

Default behavior:

- read `GET /health` every 2500 ms;
- each individual request is bounded by a 1500 ms timeout;
- a timed-out request is actively aborted;
- successful `ready=true` -> presentation state `ready`;
- connection/request failure or non-ready response -> presentation state
  `unavailable`;
- before any resolved health projection exists -> `checking`;
- React cleanup prevents late responses from committing after unmount.

The monitor can recover from unavailable back to ready without page reload.

## Presentation state

Health presentation uses one shared three-state classifier:

- `ready`
- `unavailable`
- `checking`

The same classification drives:

- sidebar local Runtime state;
- topbar Runtime chip;
- Overview local daemon status.

Therefore one health projection cannot render contradictory user-facing labels
such as "Unavailable" and "Checking Runtime" simultaneously.

## Failure semantics

Health failure is transport availability only.

Mission Control does not:

- fail or cancel Tasks when Runtime health becomes unavailable;
- infer that an external agent process stopped;
- release ResourceClaims or leases;
- mutate any durable Runtime row;
- start or restart the Runtime daemon.

Recovery remains launcher/operator responsibility. The browser merely reflects
the current reachability of the Runtime origin.

## Acceptance

- unit test proves ready -> unavailable -> ready convergence;
- hung health read is timeout bounded and its request signal is aborted;
- cleanup prevents a late response from committing;
- health presentation classifier distinguishes checking, unavailable and ready;
- real browser page initially shows Ready while disposable Runtime is live;
- stopping that exact Runtime process without reloading the page causes sidebar,
  topbar and Overview to converge to Unavailable;
- restarting the same Runtime origin without reloading the page causes all three
  surfaces to converge back to Ready;
- no additional shell, Terminal, scheduled task, watchdog or polling process is
  created;
- full frontend/Python/static gates remain green;
- independent read-only OMP audit reports PASS / ON_PLAN.

## Explicitly deferred

- launcher auto-repair changes;
- browser-triggered Runtime restart;
- service worker health monitoring;
- OS notifications;
- remote/distributed health;
- WebSocket/SSE health push;
- health-driven lifecycle mutation.
