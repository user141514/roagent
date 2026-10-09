# Post-Checkpoint-X Runtime Compatibility Recovery — 2026-10-09

Status: **Operational recovery verified; Launcher compatibility guard passed tests and independent OMP follow-up.**

Authority: `docs/WINDOWS_LAUNCHER_V1_SPEC.md`.
Checkout: `E:\roagent`, `feat/mission-control-bilingual-v2`, prior HEAD `da4cf18`.

## User-visible failure and observed evidence

The current production Runtime listener on `127.0.0.1:8000` was an old `pythonw.exe` child process, PID **37460**, created **2026-10-07 13:06 (+08:00)**, before Phase 27 landed at `da4cf18` (**2026-10-07 23:13 +08:00**). The old Runtime's `GET /health` returned `{"ready":true,"schema_version":3}`, but `GET /worktrees` returned HTTP **404** and its live OpenAPI had only **32 paths**, with no `/worktrees`. The current source and generated TypeScript client expected that route.

This is a deployment compatibility problem, not a lost SQLite Resource or worktree-canonicalization regression. A health/schema-version check alone was insufficient for the user-facing capability.

## Authorized bounded recovery

Before terminating anything, read `GET /tasks` from the **exact** listener: one Task, already **cancelled**, with no running/cancelling Tasks. Verified port owner, executable command line, DB path and process start date before stopping **only PID 37460**. Confirmed the port was unbound. Then invoked the existing Windows Desktop `RoAgent.lnk` (no new launcher implementation).

Re-observed actual state rather than trusting the launch receipt:

- New live listener PID: **19440**; `GET /health` returned ready/schema-v3;
- `GET /worktrees` returned HTTP **200**, including the known historical worktree Resource with `active_task_id=null`;
- live OpenAPI contained **35 paths**, including `/worktrees`;
- JSON-parsed `frontend/openapi.json` was structurally equal to live `GET /openapi.json`;
- repeat Desktop shortcut invocation preserved Runtime PID **19440** and Watchdog PID **76804**;
- the existing persistent `.roagent/runtime.sqlite3` was reused, not reset/replaced.

No current Task was dispatched, reconciled, cancelled or recreated. An unrelated disposable Phase 18 server on port 8012 was not touched.

## Small owning-boundary correction

The `roagent launch` entry now composes the existing Mission Control UI probe with an exact **structural OpenAPI compatibility gate** before opening the browser. It compares the committed `frontend/openapi.json` to the observed running Runtime's `GET /openapi.json`. If either side is unavailable, malformed, or structurally different, the launcher fails visibly. In particular, a still-running stale Runtime with healthy `schema_version=3` is **not** silently reused as a compatible UI host.

Invariant: `launch opens UI ⇒ live Runtime API matches the frontend's declared contract`.

Counterexample now covered: existing Runtime says healthy, but lacks Phase 27 `/worktrees` route. The launcher does not kill/restart/replace a live incompatible process automatically, because external Task effects could still be active or UNKNOWN. Operational restart requires authoritative Task safety checks as above.

No changes to Runtime Core, FastAPI routes, generated TypeScript client contract, ResourceClaim, Watchdog, Sidecar, browser-owned state or Electron. The OpenAPI snapshot is only a compatibility reference, not a new lifecycle/Task authority.

## Verification

- Before the fix, a regression test raised ImportError for the new gate (red);
- Launcher/CLI focused tests: all green after implementation;
- Final full Python tests: **214 passed**, one existing Starlette/httpx deprecation warning;
- Ruff: PASS;
- frontend TypeScript typecheck and production Vite build: PASS;
- frontend tests: **36 passed**;
- `git diff --check`: PASS;
- live probe against deployed `http://127.0.0.1:8000/`: `ServiceProbe(ready=True, detail=None)`;
- actual desktop shortcut repeat: same Runtime and Watchdog listener PIDs, `/worktrees=200`.

An independent read-only **OMP** review (no filesystem-write or shell tools, no Claude fallback) returned **PASS_WITH_NONBLOCKING** on the code delta. It confirmed fail-closed behavior and no duplicate Runtime/process or independent authority. Two non-blocking observations: the launcher spec should document the contract gate (addressed), and tests could exercise a full real OpenAPI snapshot (live structural equality checked separately). A full re-audit timed out and was not accepted as evidence. A narrower read-only OMP follow-up comparing the updated launcher spec with the implementation then returned **PASS / ON_PLAN**. Neither reviewer executed mutation tools; reviewer claims are distinct from the test results above.

## Watchdog ownership observation

At observation, Watchdog `127.0.0.1:9235/health` was Ready, `polling_fresh=true`, one active registration and zero degraded. That registration belonged to **another science conversation** (not proven to be this RoAgent chat). Its Windows Scheduled Task is enabled/Ready with interval **PT25M** and last exit code 0. It was **not** modified or re-registered. This is distinct from the historical RoAgent prompt's stated 15-minute mechanical fallback requirement.

## Recovery boundary / next action

Keep production listener and database intact. After code/contract changes, verify live OpenAPI still equals `frontend/openapi.json`; do not treat /health alone as a complete deploy gate. Never force a restart while Task/external-effect state is UNKNOWN. Only this launcher compatibility hotfix is in scope; Phase 16 / Checkpoint M / Phase 17 / Checkpoint N / Phase 27 / Checkpoint X remain accepted and closed.
