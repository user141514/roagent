# Checkpoint N Status — Windows Launcher Ownership and Idempotency

Status: **PASS / ON_PLAN**

Date: 2026-10-07  
Branch: `feat/mission-control-bilingual-v2`  
Authority: `docs/WINDOWS_LAUNCHER_V1_SPEC.md`

## Independent reviewer

Checkpoint N was executed as an independent **read-only OMP** review through Orca.

- OMP only; no Claude fallback
- reviewer terminal did not modify repository files
- reviewed the actual post-`d0eaf8a` delta plus Phase 17 authority and live acceptance evidence

Reviewer verdict:

> **PASS / ON_PLAN**

No correctness blocker or plan drift was found.

## Audit attacks

The review explicitly attacked:

- duplicate Runtime creation under concurrent/repeated shortcut invocation,
- foreign or unhealthy port 8000 handling,
- the live Windows `TimeoutError` regression and its fail-safe classification,
- accidental process/PID persistence as a second truth source,
- Runtime Core ownership bypass,
- Watchdog ownership drift,
- repeated shell/terminal spawning during polling,
- shortcut reproducibility and direct `pythonw.exe` execution,
- browser-open ordering relative to Runtime/UI readiness,
- optional Watchdog/Sidecar/Relay degradation blocking Mission Control,
- backend/OpenAPI scope drift,
- Electron/Tauri scope drift,
- missing executable or live acceptance evidence.

## Reviewer findings

The reviewer confirmed:

1. **Runtime ownership remains live-observed.**  
   The launcher does not persist a PID or process-running boolean as product
   authority. Health and Mission Control readiness are reread from the live
   loopback service.

2. **Loopback timeout handling remains fail-safe.**  
   A timeout before TCP connection is treated as unreachable so launcher may
   attempt one startup. A genuinely reachable foreign listener still proceeds
   to the `/health` classification path. If a hidden listener prevents the new
   Runtime from binding, the spawned child exits or readiness times out; the
   launcher never kills or adopts the unknown process.

3. **Repeated launch is serialized and reuses Runtime.**  
   The startup lock covers probe, possible spawn, and readiness reread. Live
   Windows evidence showed the same listener PID across repeat shortcut launch
   and zero lingering launcher processes.

4. **Runtime Core remains sole durable product authority.**  
   Browser, launcher, shortcut, health state, and Watchdog state do not become
   Task/resource/lifecycle truth.

5. **Watchdog ownership is preserved.**  
   Launcher only probes the existing health endpoint, may invoke the existing
   silent Watchdog launcher once on failure, then rereads health. Sidecar and
   OMP Browser Relay remain observation-only dependencies.

6. **Recurring polling remains windowless.**  
   The user-facing shortcut targets `pythonw.exe` directly. The existing
   Watchdog uses `pythonw.exe`; the 15-minute mechanical fallback uses
   Task Scheduler -> `pythonw.exe + .pyw`; Relay auto-start uses
   `CREATE_NO_WINDOW`.

7. **Mission Control readiness is independently gated.**  
   A healthy Runtime API is not sufficient: the built Mission Control root must
   also be identified before browser open.

8. **No Electron/Tauri or unrelated API scope entered Phase 17.**

## Executable evidence

Before Checkpoint N:

- `npm --prefix frontend run typecheck` — PASS
- `npm --prefix frontend run build` — PASS
- `uv run pytest -q` — **190 passed**
- `uv run ruff check .` — PASS
- `git diff --check` — PASS

The only test warning was the pre-existing Starlette/httpx deprecation warning.

## Live Windows evidence

Recorded in `audits/PHASE17_WINDOWS_LAUNCHER_ACCEPTANCE.md`:

- actual Desktop `RoAgent.lnk`,
- direct `pythonw.exe` target,
- idempotent shortcut replacement,
- real Runtime startup on port 8000,
- schema-v3 health,
- same-origin bilingual Mission Control,
- repeat-launch Runtime reuse,
- unchanged Watchdog process baseline,
- visible fatal launcher error path,
- real RoAgent Agent/Goal/Task/worktree provisioning,
- Runtime Core-backed abandon and claim release.

## Non-blocking observation

The live Runtime uses `.roagent/runtime.sqlite3`. While the Runtime is active,
its SQLite WAL/SHM files can make `.roagent/` appear as untracked local runtime
data. Those files are not part of launcher source or authority and were not
included in acceptance commits.

## Acceptance

Checkpoint N is accepted as **PASS / ON_PLAN**.

Phase 17 — Windows one-click launcher is complete at the V1 boundary.
Native packaging, tray behavior, auto-update, and Electron remain deferred.
