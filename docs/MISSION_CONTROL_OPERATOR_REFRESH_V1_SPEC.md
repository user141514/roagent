# Mission Control Operator Refresh — Phase 26

Status: implementation slice

## Goal

Provide an explicit operator-triggered authoritative refresh when Runtime remains
healthy but another client changes durable data.

This intentionally does not introduce continuous global polling.

## Authority

Runtime Core remains the sole durable authority. The browser refresh action only
rereads existing APIs.

## Behavior

A topbar `刷新 / Refresh` action is available only while Runtime health is
Ready.

The action:

1. synchronously rejects duplicate refresh clicks;
2. performs one authoritative inventory refresh through the existing reconnect
   batch/generation coordinator;
3. if inventory succeeds, rereads the current selected projection once;
4. uses existing generation/selection fences at final commit boundaries;
5. releases its local UI lock when finished.

Selected Task refresh uses the existing Task snapshot/detail gates.
Goal, Artifact/Task-Artifacts, and Channel use the existing reconnect detail
selection fences.

Events remain explicit/manual diagnostics.

## Safety boundaries

- no new backend/API route;
- no lifecycle inference or mutation;
- no continuous inventory polling;
- no browser durable cache authority;
- no Runtime/launcher/watchdog restart;
- no WebSocket/SSE/service worker.

## Acceptance

- helper tests cover inventory failure, cleanup before detail refresh, and
  successful inventory->detail ordering;
- Runtime stays healthy while an external client creates a Goal;
- the browser does not discover it after waiting;
- clicking Refresh makes Existing Goals change 0 -> 1;
- with that Goal selected, an external client creates a bound Task;
- the selected Goal remains at Bound Tasks=0 until Refresh;
- clicking Refresh makes Bound Tasks change 0 -> 1;
- full gates and independent OMP review are green.
