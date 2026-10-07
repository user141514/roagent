# Phase 17 Windows Launcher Live Acceptance

Status: **PASS** on pc2 for Phase 17.4 live launcher acceptance.

Date: 2026-10-07  
Branch: `feat/mission-control-bilingual-v2`  
Authority: `docs/WINDOWS_LAUNCHER_V1_SPEC.md`

## Scope

This acceptance exercised the real Windows shortcut, background Runtime startup,
same-origin Mission Control serving, repeat-launch reuse, Watchdog reuse, visible
failure behavior, and a real Runtime Core Task lifecycle.

No Electron/Tauri surface was introduced. Runtime Core remained the sole durable
product authority.

## Desktop shortcut

Installed shortcut:

- path: `C:\Users\Administrator\Desktop\RoAgent.lnk`
- target: `E:\roagent\.venv\Scripts\pythonw.exe`
- arguments:
  `-m roagent.cli --db "E:\roagent\.roagent\runtime.sqlite3" launch --repo-root "E:\roagent"`
- working directory: `E:\roagent`

The installer was run twice. Desktop read-back still showed exactly one
`RoAgent.lnk`, proving idempotent replacement rather than duplicate shortcut
creation.

The user-facing launch path is windowless because the shortcut targets
`pythonw.exe` directly rather than PowerShell or `cmd.exe`.

## Live Runtime startup and same-origin UI

Before launch, port 8000 had no listener.

The first live shortcut attempt exposed a Windows-only classification bug:
loopback TCP connect timed out and was incorrectly classified as an occupied
foreign Runtime. The visible `RoAgent Launcher` error dialog proved the fatal
failure path remained observable despite `pythonw.exe`.

A regression test was added and the launcher now classifies loopback
`TimeoutError` as unreachable. This remains safe: a genuinely occupied port
still accepts the TCP connection and is then classified by `/health`; a
misclassified unreachable port still fails safely if the spawned Runtime cannot
bind.

After the fix, the real shortcut produced:

- `GET http://127.0.0.1:8000/health` ->
  `{"ready":true,"schema_version":3}`
- `GET http://127.0.0.1:8000/` -> HTTP 200
- page title -> `RoAgent 任务控制台 · Mission Control`
- Runtime command line ->
  `pythonw.exe -m roagent.cli ... serve --host 127.0.0.1 --port 8000 --ui-dir E:\roagent\frontend\dist`

The listener process was the base Python child of one venv `pythonw.exe`
redirector process. Those two Windows processes are one logical Runtime startup
chain, not two Runtime instances.

## Repeat-launch idempotency

The shortcut was launched a second time after Runtime readiness.

Observed after the second invocation:

- listener PID remained unchanged at the same live Runtime process,
- no launcher process remained running,
- no second Runtime listener appeared,
- Watchdog `pythonw.exe` process count remained unchanged at its pre-launch
  baseline of two processes (existing redirector/worker chain).

Therefore repeated shortcut invocation reused the existing Runtime and Watchdog.

## Watchdog / optional local services

Launcher behavior is:

1. Runtime readiness is mandatory.
2. Mission Control root readiness is mandatory.
3. Watchdog is probed through its existing health endpoint.
4. Watchdog recovery may invoke its existing silent launcher once.
5. Subsequent waiting is HTTP polling only; it does not repeatedly spawn shell
   processes.
6. Sidecar and OMP Browser Relay are observation-only dependencies.
7. Optional-service degradation is surfaced as a warning and does not block
   Mission Control.

The 15-minute mechanical fallback remains independently projected through
Windows Task Scheduler using `pythonw.exe + fixed-action-current.pyw`.

During this acceptance the OMP Browser Relay was also restored to matching
discarded-tab protocol version 1, and current conversation targets became
discoverable again.

## RoAgent self-test through Runtime Core

The Runtime launched by the shortcut was exercised through RoAgent's own CLI and
FastAPI surfaces.

Created:

- ACTIVE Agent: `agent_174296f165e64806a8822edcf7d0521f`
- Goal: `goal_b7358c02cdba49c0aae766cbbfec4f9d`
- PENDING Task: `task_096eba95063e4a07b469ee9e985ff8f1`
- canonical worktree ResourceClaim:
  `C:\Users\Administrator\AppData\Local\Temp\roagent-launcher-live-task`

FastAPI read-back confirmed the Task was `pending` and the canonical worktree
claim was active.

Then `task abandon` was executed through RoAgent. Read-back confirmed:

- Task state -> `cancelled`
- `/tasks/<id>/worktree` -> `ResourceClaimRequiredError`

That proves the active worktree claim was released through Runtime Core rather
than by launcher/browser state.

## Acceptance result

Phase 17.4 acceptance criteria are satisfied:

- built Mission Control loads from the Runtime origin,
- Runtime health is ready and schema-compatible,
- repeated launch reuses the same Runtime,
- Watchdog process count does not increase,
- Mission Control opens only after readiness gates,
- fatal failure is visibly surfaced,
- optional-service behavior remains non-blocking,
- a real RoAgent Task provisioning/abandon lifecycle succeeds through the
  launched Runtime.

Checkpoint N remains the independent acceptance gate for the complete launcher
slice.
