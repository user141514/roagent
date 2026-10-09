# Windows Launcher V1 Specification

Status: implementation authority for the post-Checkpoint-M launcher slice.

## Objective

Provide a real one-click Windows entry point for RoAgent Mission Control without
introducing Electron or another durable state owner.

User flow:

```text
double-click RoAgent desktop shortcut
  -> serialize concurrent launch attempts
  -> reuse a healthy RoAgent Runtime when present
  -> otherwise start exactly one background Runtime
  -> wait for authoritative /health readiness
  -> verify the built Mission Control root and live OpenAPI contract compatibility
  -> reuse or recover the existing Watchdog through its supported silent launcher
  -> observe Sidecar / browser-relay health without taking ownership of them
  -> open Mission Control
  -> show a visible Windows error/warning when required or optional services fail
```

Success means repeated shortcut clicks do not create duplicate Runtime or
Watchdog processes, Mission Control opens without a persistent console window,
and Runtime Core remains the only durable authority for product state.

## Model and ownership

### Runtime

- Runtime Core remains the sole lifecycle/resource/Task authority.
- The launcher owns only startup orchestration.
- `/health` is a rebuildable live observation, not durable truth.
- The launcher must not persist a Runtime PID or process-running boolean as an
  independent authority.
- If port 8000 is reachable but does not identify a ready RoAgent Runtime, fail
  closed and show the user an error. Never kill an unknown listener.

### Mission Control frontend

- `frontend/dist` is built during shortcut installation.
- `roagent serve` may optionally mount that built directory at `/` after API
  routes, so the UI and API share one origin.
- Static UI serving is an adapter concern only and must not change OpenAPI or
  Runtime Core behavior.
- Post-Checkpoint-X compatibility gate (2026-10-09): a schema-v3 `/health`
  response alone does not prove that an older, still-running Runtime implements
  the current frontend API. Before opening the browser, compare the checked-in
  `frontend/openapi.json` with the live `GET /openapi.json` as JSON objects.
  A missing, unreadable, or different contract must fail visibly without
  killing, restarting, or adopting the existing Runtime. The operator may
  restart it only after checking active Task/external-effect safety.
- The contract snapshot is a deploy-time compatibility requirement, not
  lifecycle, Task, or resource authority. Matching JSON key order/whitespace
  is irrelevant; the semantic OpenAPI structure must match.

### Launcher singleton

- A per-user launcher lock serializes only the startup transaction.
- A second invocation while the lock is held exits without starting or killing
  anything; the first invocation remains responsible for opening the UI.
- After the lock is released, later invocations re-read health and reuse the
  already-running Runtime.

### Watchdog and related local services

- Watchdog remains owned by its existing durable registry and current silent
  launcher under `%LOCALAPPDATA%\chat-watchdog`.
- Probe `http://127.0.0.1:9235/health` before starting anything.
- If Watchdog is unavailable, invoke the existing
  `start-current-watchdog.cmd` hidden, then re-read health.
- Watchdog failure is non-blocking for Mission Control and produces a visible
  warning.
- Sidecar (7337) and the OMP browser relay (9224) are observed only. RoAgent
  does not create a second lifecycle controller for them.

## Commands

Development / verification:

```text
npm --prefix frontend run typecheck
npm --prefix frontend run build
uv run pytest -q
uv run ruff check .
git diff --check
```

Runtime with built Mission Control:

```text
uv run roagent --db .roagent/runtime.sqlite3 serve --host 127.0.0.1 --port 8000 --ui-dir frontend/dist
```

Launcher:

```text
uv run roagent --db .roagent/runtime.sqlite3 launch --repo-root .
```

Shortcut installation:

```text
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/install_roagent_shortcut.ps1
```

## Project structure

- `src/roagent/api.py`: optional static Mission Control mount; adapter only.
- `src/roagent/cli.py`: `serve --ui-dir` and thin `launch` entry point.
- `src/roagent/launcher.py`: health probes, startup lock, background process
  orchestration, Watchdog best-effort recovery, browser open, Windows messages.
- `scripts/install_roagent_shortcut.ps1`: build frontend and create/update the
  Desktop `.lnk`.
- `tests/test_launcher.py`: launcher behavior and duplicate-start protection.
- existing API/CLI tests: static UI and delegation coverage.

## Testing strategy

### Small / unit

- classify Runtime health as ready, unreachable, or foreign/unhealthy;
- second launcher invocation cannot spawn a Runtime while the lock is held;
- healthy Runtime is reused without spawning;
- Runtime is spawned once when unreachable and readiness is polled;
- foreign port response fails without spawn/kill;
- Watchdog healthy path is reused;
- Watchdog start failure becomes a warning and does not block Runtime/browser;
- browser open occurs only after Runtime readiness and an OpenAPI contract match;
- an old but healthy schema-v3 Runtime missing a new route must be rejected
  without spawning, stopping, or adopting any process.

### Medium / integration

- FastAPI serves `frontend/dist/index.html` and assets while `/health` and other
  API routes retain precedence;
- CLI passes `--ui-dir` to the FastAPI adapter;
- real Windows launcher is invoked twice and the Runtime/Watchdog process counts
  do not increase on the second invocation.

### Live Windows acceptance

- install/update the actual Desktop `RoAgent.lnk`;
- launch through `pythonw.exe` with no persistent terminal window;
- Runtime readiness is observed from `/health`;
- Mission Control root returns the built bilingual UI;
- live OpenAPI matches the frontend's versioned contract before browser open;
- repeated launch reuses Runtime and Watchdog;
- a Watchdog problem does not block Mission Control;
- failure path is visible to the user.

## Boundaries

Always:

- bind local services to loopback;
- use live health/read-back after every service start;
- preserve Runtime Core as the only product authority;
- use the existing Watchdog launcher rather than creating another registry or
  daemon implementation;
- keep logs under the user's local application-data directory.

Never:

- add Electron/Tauri in this slice;
- kill an unknown process because a port is occupied;
- persist browser/UI state as Runtime truth;
- create a second Watchdog registry or scheduler;
- translate machine protocol values;
- require Watchdog success before opening Mission Control.

## Success criteria

1. `roagent serve --ui-dir frontend/dist` serves UI + existing API on one origin.
2. A healthy existing Runtime causes zero new Runtime processes.
3. An unreachable Runtime causes exactly one background Runtime start.
4. Concurrent/repeated launcher invocation cannot create duplicate Runtime
   processes.
5. Watchdog health is reused; recovery uses only its existing silent launcher.
6. Watchdog/Sidecar/relay degradation is visible but non-blocking.
7. The actual Desktop shortcut launches via `pythonw.exe` and leaves no
   persistent console window.
8. Mission Control opens only after Runtime readiness and the frontend/live
   OpenAPI contract match are independently reread. Mismatch fails visibly,
   without auto-killing or replacing the running Runtime.
9. Full Python/Ruff/frontend/build/diff gates pass.
10. Independent OMP Checkpoint N reports PASS / ON_PLAN.

## Open questions

None for V1. Native packaging, tray behavior, auto-update, and Electron remain
explicitly deferred.
