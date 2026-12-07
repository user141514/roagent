# RoAgent / Orca-sub Worker Lifecycle v1 — PC2, 2026-10-13

## Goal and authority

Prevent supervised CLI processes created through orca-sub / detached missions from accumulating **after their work finishes**, without terminating another person's session or introducing duplicate cleanup agents.

Verified Orca source at E:/DevRuntime/orca-sub-src, HEAD 9336bca0:

- src/main/runtime/rpc/methods/mission.ts creates a detached Run and calls DetachedMissionRunService.supervise.
- src/main/runtime/orchestration/detached-mission-run-service.ts starts supervised workers within the mission's concurrency limit.
- src/main/runtime/orchestration/worker-terminal-ownership.ts distinguishes active, reclaimable, retained, release_pending, release_unknown and released terminals. Only succeeded/failed workers with owned resources become reclaimable.
- src/main/runtime/rpc/methods/orchestration-worker-release-completion.ts verifies terminal ownership, archives output, closes the exact agent terminal, and confirms physical termination before declaring released.

**Invariant:** A Task being complete does not prove its process exited. An active or human-waiting worker is never automatically killed, and an uncertain release is never auto-retried.

## Native release protocol

1. Read Orca's worker-list. Require a complete and matching Dispatch ID, resource ID, owner/origin Dispatch, and terminal handle, with worker terminalState=reclaimable, workerState=succeeded/failed, and ownershipState=owned.
2. Observe the same resource twice, spanning at least 300 seconds. The Orca `runtimeId` must be present and unchanged; daemon restart or an unavailable Orca snapshot resets the eligibility window.
3. Query the fresh authoritative inventory again immediately before action; fail closed on any state or identity change.
4. Commit an atomic, durable SQLite claim BEFORE making a native worker-release RPC. A crash or second RoAgent instance cannot create another release call for the same Dispatch.
5. Orca itself archives transcript/terminal output and checks physical termination. RoAgent never calls taskkill, worker-stop or process-name killing.
6. Unconfirmed outcomes remain unknown, with no automatic retry. Cap all scans at two native release requests.

Implementation:
- src/roagent/orca_worker_reaper.py: bounded observation and native release
- src/roagent/orca_reaper_journal.py: cross-process external-effect fencing, attention count and last receipt
- src/roagent/orca_reaper_service.py: singleton background service and atomic heartbeat
- src/roagent/api.py: local authenticated GET and POST /studio/orca/worker-reaper
- frontend/src/components/orca-worker-lifecycle.tsx: native state dashboard and background heartbeat

## Automatic monitoring installed on PC2

- Windows Scheduled Task name: RoAgentOrcaWorkerReaper
- Trigger: user logon; MultipleInstances=IgnoreNew
- Restart: maximum three failure retries, five minutes apart
- Executable: E:/roagent/.venv/Scripts/pythonw.exe, module roagent.orca_reaper_service
- State: E:/roagent/.roagent/runtime-orca-reaper.sqlite3, .lock and -heartbeat.json
- Poll: every 60 seconds when Orca is reachable, every 180 seconds offline
- Windows venv Python launcher creates a launcher+interpreter process chain, not two independent monitors. A kernel-level file lock permits only one loop.
- Duplicating Start-ScheduledTask was tested: owner heartbeat PID stayed unchanged.
- Initial live process sample: approximately 19 MB for the Python interpreter and 0.09 total CPU seconds. An offline Orca runtime produced no termination requests.

Install or update: powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/install_orca_reaper_task.ps1 -StartNow

Uninstall: powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/uninstall_orca_reaper_task.ps1

Uninstall verifies the exact task action and preserves journal evidence. No Git worktrees, other Scheduled Tasks, provider credentials or global proxy settings were modified.

## Verification and limits

Synthetic adversarial checks cover user-owned, retained, active, blocked, duplicate, changed-identity and uncertain workers; crash recovery, runtime-incarnation fencing, cross-process fencing, offline behavior, rate limiting and a singleton Windows service. Full program regression is separate.

At development time, real Orca status was stale_bootstrap / not_running. The live background service correctly recorded orca_runtime_not_running without terminating a CLI. **A real settled Orca Dispatch and its physical release remain unverified.**

**2026-10-14 audit note:** a second enabled hourly task, `AgentCLI-OrphanCleanup-PC2`, was found alongside the RoAgent native reaper. Its `-Enforce` PowerShell script lies outside this workspace's permitted file roots, so potential overlap remains unverified. No task was disabled or changed. See `docs/RECOVERED_WORKFLOWS_REFERENCE_20261014.md` for the known provenance, safe import boundary and reconciliation requirement.

This policy stops post-completion supervised-worker accumulation. It cannot infer that an active high-CPU worker is safe to kill. Preventing too many new simultaneous workers requires a separate, authoritative admission gate at mission/worker-start. RoAgent must own that launch path before applying a global active-worker budget; do not replace the user's global orca-sub command or claim ownership of independent CLI processes.
