# Phase 24 Runtime Health Convergence Acceptance

Status: implementation complete, pending Checkpoint U acceptance

Date: 2026-10-07  
Branch: `feat/mission-control-bilingual-v2`  
Authority: `docs/MISSION_CONTROL_RUNTIME_HEALTH_V1_SPEC.md`

## Problem reproduced

Mission Control previously fetched Runtime health only once at page mount.

A later Runtime crash or restart therefore left the browser with a stale
transport projection. The most dangerous case was a dead Runtime still shown as
Ready.

## Implementation

`frontend/src/runtime-health.ts` now provides:

- `monitorRuntimeHealth()`;
- `RuntimeHealthTimeoutError`;
- shared `runtimeHealthState()` presentation classification.

The in-page monitor:

- polls the existing `GET /health` endpoint every 2500 ms;
- bounds each request to 1500 ms;
- aborts a hung request;
- projects request failure/non-ready response as `ready:false`;
- recovers to `ready:true` on the next successful health response;
- prevents a late response from committing after React cleanup.

No OS process, shell loop, Task Scheduler job, watchdog or launcher behavior was
added.

## Unified presentation

The same tri-state health classification now drives:

- sidebar local Runtime state;
- topbar Runtime chip;
- Overview local daemon state.

States:

- ready;
- unavailable;
- checking.

A first browser acceptance pass exposed one presentation defect: sidebar/topbar
correctly showed Unavailable while Overview still mapped every non-ready value to
Checking Runtime.

That mapping was removed. The final implementation uses the shared classifier in
all three surfaces.

## Frontend regression tests

Health-specific coverage proves:

1. ready -> unavailable -> ready convergence;
2. hung health request is timeout bounded and its signal is aborted;
3. cleanup prevents a delayed response from committing;
4. explicit `ready:false` maps to unavailable while absent health maps to
   checking.

Combined frontend result:

`npm --prefix frontend test` — **26 passed**

## Real browser acceptance

Disposable Runtime database:

`C:\Users\Administrator\AppData\Local\Temp\roagent-phase24-health.sqlite3`

Runtime origin:

`http://127.0.0.1:8019/`

The production-built Mission Control was opened in a real Edge tab.

### Initial live state

While the exact disposable Runtime listener was live, the same page displayed:

- sidebar: `就绪 / Ready`;
- topbar: `运行时就绪 / Runtime ready`;
- Overview local daemon: `就绪 / Ready`;
- schema: 3.

### Runtime stopped

The listener identity was read back from Windows and confirmed to be the
disposable Phase 24 Runtime before termination.

That exact listener process was stopped.

The browser page remained open and was not reloaded.

After the next health-monitor cycle, the same page displayed:

- sidebar: `不可用 / Unavailable`;
- topbar: `运行时不可用 / Runtime unavailable`;
- Overview local daemon: `不可用 / Unavailable`;
- inspector health:
  `{"ready": false, "status": "unavailable", "message": "Failed to fetch"}`;
- schema placeholder rather than stale schema truth.

No lifecycle object was mutated.

### Runtime restarted

The same Runtime database and same `127.0.0.1:8019` origin were started again.

The page still remained open and was not reloaded.

After the next health-monitor cycle, all three presentation surfaces converged
back to Ready and schema 3.

This proves health recovery is in-session and does not depend on page reload or
launcher relaunch.

## Full gates

After the final shared-health-classifier fix:

- `npm --prefix frontend test` — **26 passed**
- `npm --prefix frontend run typecheck` — PASS
- `npm --prefix frontend run build` — PASS
- `uv run pytest -q` — **205 passed**
- `uv run ruff check .` — PASS
- `git diff --check` — PASS

Only the existing Starlette/httpx deprecation warning remains.

## Scope

No Runtime Core transition changed.
No FastAPI route changed.
No launcher behavior changed.
No Watchdog behavior changed.
No shell/Terminal polling loop was introduced.
No scheduled task was introduced.
No WebSocket/SSE/service-worker path was introduced.
