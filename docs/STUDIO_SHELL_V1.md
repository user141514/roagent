# RoAgent Studio V2 — Orca-style terminal-first Work shell

Date: 2026-10-12. Status: real Windows PTY Work implemented; Chat API route, encrypted key setup and conversation/history are implemented and locally tested. Live paid third-party inference and the Codex ChatGPT model Turn remain unverified. See CHAT_API_ROUTING_V1.md.

## User outcome

New Studio sessions default to **Work**, not the former seven-panel Mission Control and not the old Task-provision form.

- Left: Project → Worktree from Orca (when online), local Git, or Runtime-known worktrees as last fallback. The plus-folder control accepts a single verified local Git root and remembers it in browser presentation storage; it does not create tasks, branches or worktrees.
- Top: Chat / Work switch; appearance and small secondary settings button.
- Right Work: native Windows terminal tabs in the selected worktree. One-click New Terminal, PowerShell/Codex/Claude launch presets, full ANSI rendering, two-pane split, double-click rename, close, and refresh.
- Right Chat: Claude-inspired composer with API Route (default), active optional Codex CLI and paused legacy OMP history. Codex uses native ChatGPT account/model discovery, per-conversation model pinning and confirmed Stop; SQLite owns conversation history. API mode requires its own configured key. Successful live Codex model inference remains unverified on PC2 because both ChatGPT/OpenAI HTTPS probes timed out.
- Legacy Goals/Tasks/Artifacts controls are preserved in secondary Settings for continuity; opening an ordinary terminal does NOT require a Goal, Task or ResourceClaim form.

The visual shell is an independently authored RoAgent design based on Orca's *worktree → terminal → tab/pane* information architecture. No proprietary Orca/Claude/Codex code, private records, session tokens or font files were copied. MIT-licensed xterm.js renders terminals.

## Model and ownership

A Studio terminal is an explicitly created local user shell, NOT a RoAgent Action Task and NOT an Orca Dispatch. It cannot transition a Runtime task, accept Task SUCCEEDED, or acquire a ResourceClaim.

- Identity: server-issued terminal_id, process PID, creation timestamp, verified worktree, preset.
- User action: a button click is required to start a PTY or split. No automatic start from selecting a directory or changing modes.
- New terminal startup allowlist: Windows PowerShell / Codex / Claude only. User keystrokes intentionally run commands with the local OS user's permissions.
- Host/cwd: requested worktree must be an observed local Git/Orca checkout OR the exact root of another explicitly user-selected, locally verified Git checkout. It must exist. Remote-host entries and arbitrary non-Git paths are rejected. Stored sidebar preferences never grant write authority without re-verification.
- Capacity: eight concurrently managed PTYs max; scrollback retained in API memory up to 160k characters per session.
- State: terminal sessions live for the lifetime of their FastAPI process. Chat↔Work navigation and browser page reload preserve the server-owned sessions. Graceful API shutdown terminates known sessions; after a crash, surviving child processes cannot be automatically reattached and require explicit host inspection.
- Resize: native pywinpty3 PTY resize and xterm FitAddon.
- Split: independent user-created PTY per pane; closing the visual split does not kill the other terminal.
- Backend dep: Windows-only pywinpty >=3.0.5 in pyproject.toml and uv.lock; uv lock --check passed.
- Frontend: @xterm/xterm 6.0.0 and @xterm/addon-fit 0.11.0; package-lock.json verified with npm ci.

### Local transport and security

Studio Terminal is privileged local OS functionality. Terminal HTTP endpoints require both a short-lived application-process token and direct loopback access. The token endpoint checks remote peer localhost/127.0.0.1/::1 as permitted, and rejects remote Origin plus cross-site Fetch Metadata. Ordinary terminal endpoints reject missing or wrong token. The feature is NOT advertised over Orca headless port, Tailscale Funnel or other network interfaces.

Endpoints:
- GET /studio/terminal-access — process-local token.
- GET /studio/agents — read-only PATH detection of Codex CLI, Claude Code and Orca, without launching agents or reading authentication state.
- POST /studio/projects/inspect — read-only validation/listing of an explicitly selected local Git root, with current access token.
- GET /studio/terminals — list sessions.
- POST /studio/terminals — create explicit PTY.
- GET /studio/terminals/{terminal_id}/output?cursor= — bounded ANSI stream and actual alive/exit status.
- POST /studio/terminals/{terminal_id}/input — send user typing.
- POST /studio/terminals/{terminal_id}/resize — fit terminal.
- PATCH /studio/terminals/{terminal_id} — rename tab.
- DELETE /studio/terminals/{terminal_id} — close and terminate session.

All terminal command effects occur under the locally authenticated OS account; no software claims a Runtime Task has succeeded just because a shell text says so.

## Actual implementation

- src/roagent/local_terminal.py: native PTY manager, limits, output buffer, read/send/resize/close; Codex interactive preset sends `codex --no-daemon`.
- src/roagent/local_agents.py: bounded nonexecuting local CLI discovery; identifies Codex/Claude as terminal agents and Orca as separate orchestrator.
- src/roagent/api.py: trusted-loopback session key and typed terminal HTTP routes, cleanup at shutdown.
- pyproject.toml / uv.lock: Windows pywinpty3.
- frontend/package.json / package-lock.json: xterm libraries.
- frontend/src/components/terminal-workspace.tsx: terminal tabs, native renderer, input, split, rename, close, refresh.
- frontend/src/terminal-workspace.css: full-height Orca-style Work presentation.
- frontend/src/components/studio-shell.tsx: replaces old Task form/log Work pane with TerminalWorkspace.
- frontend/vite.config.ts: /studio routed to local FastAPI.
- tests/test_local_terminal.py and tests/test_local_agents.py: auth, no Task mutation, agent executable discovery, direct Codex preset flags, Git path, rename/close/input/resize and bounded buffer.

## Recorded real acceptance

- Direct local pywinpty smoke: spawn Windows PowerShell in E:/roagent, send command, read real output, resize, rename, close.
- FastAPI TestClient: 4 security/functionality tests passing; unauthorized origin, remote peer, missing token and arbitrary path rejected. Task event ledger unchanged.
- Real Chromium browser through Vite localhost:5178 and disposable API localhost:8000:
  - fresh Studio landed in Work with a real Git project tree and no Task form;
  - clicking New Terminal created a real Windows PTY;
  - command typed into the actual xterm UI yielded the expected PowerShell output;
  - split created a second independent PTY;
  - 390px mobile layout had no page overflow;
  - Chat/Work switching preserved both server-side terminal sessions;
  - no Runtime Task events were added;
  - both test PTYs were closed at test end.
- Production game/robots, other projects, Orca daemon port 6768, legacy Runtime Worktree claims and Tailscale service were not altered.

## Codex elevated-Windows startup repair (2026-10-12)

Actual symptom: PC2 Windows elevated CMD/PowerShell ConPTY launches Codex 0.160.1 TUI but its shared Windows daemon rejects inherited Administrator privileges and exits. Official interactive alternative `--no-daemon` succeeds in both CMD and PowerShell without logout/reinstall.

Repaired the current-user PATH shim:
`C:\Users\Administrator\.codex\tools\bin\codex.cmd` now defaults to `--no-daemon` for interactive use, while preserving noninteractive subcommands. Original backed up to `codex.cmd.before-local-no-daemon.20261012.bak` in the same folder. This is separate from npm's upstream launcher; it does not alter Codex binaries, saved accounts or sessions.

RoAgent launches the Codex terminal with `codex --no-daemon` even if an upstream package update changes the shim. Real ConPTY tests observed the TUI banner in both CMD and RoAgent (about 3.6 seconds for the backend preset), with no daemon-elevation error; disposable test terminals were closed.

Local Agent detection is executable/PATH recognition, NOT proof of credentials, model availability or network connectivity. Orca is not listed as a direct agent launch preset.

## Chat lifecycle acceptance (2026-10-13)

- OMP Turn state is now explicit: queued/running/cancelling -> completed, failed, cancelled or unknown. OMP automatic retry is disabled in the per-turn child; Stop is committed as a request, and only an observed terminal abort confirms cancellation.
- On API shutdown, unresolved Chat Turns become unknown before closing owned children. Late worker output cannot overwrite a terminal result. UI selection and history polls are fenced against stale responses.
- Live Chromium acceptance verified synthetic Send -> Stop -> Cancelled -> Reload, no Runtime Task events and 390px mobile without overflow. The expanded 2026-10-13 regression now passes 349 Python tests and 56 frontend tests.
- Orca, Codex, Claude, OMP evidence provenance, limits and architecture decisions are recorded in CHAT_LIFECYCLE_CROSS_APP_AUDIT_20261013.md.

## Electron desktop and Chat → Work acceptance (2026-10-13)

- Electron 44.7.0 runs the production React UI with a sandboxed renderer, a
  same-origin loopback proxy, and exactly one owned Python FastAPI backend.
- Chat task text can be explicitly transferred to a durable Work handoff;
  the transfer itself does not execute a shell command or Runtime Task.
- The operator explicitly creates an attached Windows PTY, performs real
  checks, and records an immutable human review with output SHA-256.
- A full real Electron acceptance executed Python module tests, React build,
  Ruff and Git diff in the PTY; all four returned verified PASS. The UI
  restored the reviewed record and same PTY after page reload. The test PTY
  and owned Electron loopback server were closed afterward.
- Electron supports native React input/confirm dialogs; no browser prompt
  is required to add a local Git root, rename a terminal or confirm shutdown.
- On API restart, unresolved attached Work handoffs lose their live terminal
  binding and become prepared again, retaining prior terminal identity and
  loss time. Previously reviewed records stay immutable. Verified using real
  PTY across two owned Python Runtime lifetimes.
- Desktop launcher shortcut is installed as RoAgent.lnk; the earlier browser
  launcher was backed up. Full design and evidence: ELECTRON_CHAT_WORK_V1_20261013.md.

## Not yet implemented

- Independent account re-login for a fresh OAuth identity remains unverified. A real Codex ChatGPT inference and Electron send/reload were verified earlier on PC2 after correcting its loopback proxy routing; see CODEX_WININET_PROXY_FIX_20261013.md. Independent API Key gateway testing remains separate.
- Orca's durable multi-client terminal restoration after API death, remote PTY, multi-user authorization, parent/child worker orchestration and Task/Dispatch reconciliation.
- Explicit supervised Orca-sub worker and a bridge to Runtime exclusive Worktree Claim require separate audit before enabling.

Next action: validate one real settled Orca-sub supervised worker through native worker-release while the Orca Runtime is online; do not create a paid mission only to satisfy a cleanup smoke test. The new Windows logon monitor and original violet-watercolor UI are documented in ORCA_WORKER_LIFECYCLE_V1_20261013.md. Portable Electron/Python packaging remains separate.
