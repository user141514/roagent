# RoAgent Electron Studio — Chat to Work Lifecycle (PC2, 2026-10-13)

## Goal and boundaries

Desktop interaction through Electron, not the browser-first launcher: prepare a durable Chat-to-Work proposal, explicitly create a real Windows PTY, execute and inspect a multi-step developer task, then record a manually reviewed receipt. Chat text alone must never launch an agent, run a command, or mutate a Runtime ActionTask.

This is a **source-checkout desktop edition** based in E:/roagent. It still needs local Python .venv and frontend/node_modules. It is not a standalone redistributed installer. Successful external Codex/OpenAI inference is not claimed.

## Desktop ownership

- Electron 44.7.0 main process in frontend/desktop/main.cjs uses contextIsolation, Chromium sandbox and disabled Node integration. Renderer has no direct filesystem/Node bridge.
- The owned child Python API is launched by frontend/desktop/runtime-service.cjs and frontend/desktop/backend_host.py on a dynamically allocated 127.0.0.1 port. Server identity is verified through its OpenAPI contract.
- frontend/desktop/frontend-server.cjs serves built React assets and the trusted local API from one same-origin loopback host; cross-site Origin, unexpected Host and remote access are rejected.
- Desktop quit closes the local UI server first, then requests bounded graceful shutdown of only the Python process it created. FastAPI owns its Chat, Work PTY and RuntimeCore states; a window refresh does not kill any session.
- Sensitive OAuth URLs may only be opened using a fixed allowlist of official HTTPS hosts. No tokens, cookies, proprietary code or vendor font files are copied to the Electron application.

## Durable Chat-to-Work model

Prepared: the user explicitly clicked Transfer to Work. WorkHandoffs SQLite records task text, optional source conversation, verified Git worktree, and idempotent request ID. **No process has started.**

Attached: only a separate explicit action creates an owned Windows PowerShell and binds its exact terminal ID. The handoff itself never sends the task text as a shell command.

Reviewed: after real checks, an operator records observations from the Work UI; API stores an immutable note and SHA-256 of bounded output visible from the exact bound terminal. This is an operator receipt, NOT a Runtime Task SUCCEEDED or a proof of every statement in the note.

Lost PTY ownership: on API restart or explicit terminal removal, unreviewed attached records are requeued to prepared with previous_terminal_id and terminal_lost_at retained. A later process cannot claim the old PTY by guessing its PID. The user must create and bind a new terminal, while previously reviewed evidence is untouched.

The model reuses Orca's separation of client attachment, owned execution, terminal exit, and durable checkpoint, without claiming to implement Orca-style daemon-wide PTY reattachment.

## Real acceptance on PC2

The test scripts/qa_electron_chat_work.cjs uses disposable SQLite and an isolated Electron profile while operating a **real Electron window and Windows pywinpty terminal**. It uses only the E:/roagent repository and no paid model calls.

Observed successful sequence:

1. Type the complex verification task in Chat and explicitly transfer it to Work.
2. Verify the durable prepared receipt and zero PTYs, then click Create and attach PowerShell.
3. Observe a real PowerShell ready prompt before sending commands. The terminal actually executes four independent gates: Python test suite for handoff/lifecycle/terminal, React production build, Ruff, and Git diff check. All four yielded verified PASS lines.
4. Fill the in-page review editor; API saves the immutable human note and output SHA-256.
5. Reload the Electron document and confirm the same reviewed record, bound terminal identity, and unchanged Runtime Task event ledger.
6. Explicitly close the test PTY; confirm zero active sessions. Quit Electron and confirm that its own local UI listener is closed.

Result: ELECTRON_CHAT_WORK_REAL_TASK=PASS. Evidence images 01–06 and 04b are in D:/Tools/roagent-ui-preview/roagent-electron-chat-work-evidence/.

Final regression on PC2: 317 Python tests passed, 50 frontend tests passed, TypeScript/Vite production build and Ruff passed, and npm audit reported zero vulnerabilities. The full real Electron multi-gate task was rerun after the recovery fix and returned ELECTRON_CHAT_WORK_REAL_TASK=PASS again.

A separate real Electron test verified native React dialogs for project entry, tab rename and terminal close confirmation. Cancellation left the process alive; confirmation removed its owned PTY. ConPTY ANSI positioning can place PASS text without a preceding LF, so a distinct terminal-gate module requires a complete line-ending marker and rejects echoed source-command text.

The restart test frontend/tests/desktop-restart.test.mjs created a real PowerShell under one owned Python Runtime, shut down that owner, reopened the same SQLite in a new Runtime, and confirmed the old terminal ID moved to previous_terminal_id rather than being presented as live. This is verified recovery of the **handoff record**, not of the previous PTY process.

## Use

Desktop link: C:/Users/Administrator/Desktop/RoAgent.lnk, now verified to start E:/roagent/frontend/node_modules/electron/dist/electron.exe with E:/roagent/frontend/desktop/main.cjs.

The prior browser launcher shortcut is preserved separately as RoAgent.previous-browser.lnk. Installer: scripts/install_roagent_desktop_shortcut.ps1 (checks destination ownership and can rebuild the frontend). Developer launch: npm --prefix frontend run desktop:start.

## Not yet completed

- Fully portable signed installer that embeds Python and production assets.
- A live successful Codex/OpenAI model answer: local account/model discovery works but the provider endpoint has timed out. The real Draft-to-Work verification must not be reported as a successful AI-model Chat turn.
- True daemon-level PTY reattachment or surviving interactive terminals after the owning Desktop/API process quits.
