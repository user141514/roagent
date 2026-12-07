# RoAgent Settings — AI/Engineering reference (2026-10-16)

This document is for engineering agents reviewing RoAgent source. Do **not** render
this contract as default text in the user-facing Settings dialog. It contains
no secrets, user credentials, cookies, or serialized tokens.

## Product decision (user feedback)

The initial settings redesign displayed **four top-level categories** and
**five provider categories**. The user rejected the amount of visible content:
settings are not better because they show more. This V2 decision supersedes
the initial 4+5 layout; preserve that history only as design evidence.

Current ordinary Settings shows exactly:
- Appearance: a two-choice Light / Dark control.
- Models & Accounts: one navigation row to existing credentials/model controls.
- A low-priority Advanced Console footer action for existing Mission Control.

No separate Settings categories for workspace, Runtime, Orca, OMP compatibility,
permission explanations, architecture diagrams or internal process status.
Workspace path is already in the Studio breadcrumb; Runtime status already
appears in the sidebar, so repeating them in Settings adds no decision value.

The Models & Accounts dialog shows exactly two destinations:
- **Codex:** existing account status, login/re-login action, account refresh,
  current model selector and explicit model refresh.
- **API Key:** configured/not-configured source state, model and masked Key
  input, explicit Save and (when allowed) Clear Key. Nonstandard Base URL,
  protocol and route presets remain available through a collapsed Advanced
  connection options disclosure, only on explicit request.

Legacy OMP settings are not shown. The Chat conversation selection can still
read older OMP history; OMP adapter inference remains paused.

## Information ownership and safety invariants (AI-only reference)

- Runtime Core is the only authority for Task, resources and external effects.
  A visible Preferences action does not authorize Work terminal creation,
  agent launch, Task transition or terminal release.
- Real Codex authentication is owned by Codex. The state observed from
  /studio/chat/auth may show a local credential, but does not prove an
  actual model request will succeed. Do not label a credential "model tested".
- Codex browser auth is initiated only by the existing authorized
  /studio/chat/auth/codex/login operation; cancellation uses the existing
  /studio/chat/auth/codex/cancel route. A confirmation dialog still gates
  switching an already-authenticated account.
- The API route and Codex account are separate. API configuration is written
  only on deliberate PATCH /studio/chat/config. The stored API key is
  Windows-user-encrypted (DPAPI) when supported or comes from permitted
  environment sources. Never store the plaintext key in the UI, repository,
  browser local storage, conversation log, telemetry, or this document.
  Clearing a saved key still requires an explicit destructive confirmation.
- Existing Codex model choice only affects new conversations; it never mutates
  the provider/model identity of a previously accepted Chat turn.
- A login timeout is UNKNOWN/FAILED per authoritative server status, not
  proof that credentials were deleted. No automatic re-login or retry of
  uncertain side effects is added by opening Preferences.
- Session-only presentation preferences can use local UI storage. They are not
  authentication evidence. Changing Light/Dark never changes Runtime Task
  events.
- OMP historical provider information is unrelated to current Codex login
  and should not silently trigger OMP RPC or CLI launch.
- The user-facing dialog must display actionable errors at the point of
  failure. Hidden engineering explanations are not a reason to suppress a
  genuine user-blocking error or required destructive-operation confirmation.

## Where engineering agents should look (not user menus)

- frontend/src/components/studio-settings-center.tsx — minimal main dialog
- frontend/src/components/chat-provider-settings.tsx — Codex/API controls
- frontend/src/settings-navigation.ts — minimal exposed categories
- frontend/src/components/studio-shell.tsx — centralized entry points
- frontend/src/components/studio-chat.tsx — provider dialog lifecycle
- frontend/src/settings-center.css — responsive small settings panels
- src/roagent/api.py — API guards, real auth/config operations
- docs/CHAT_AGENT_PROVIDER_ARCH_V1.md — provider lifecycle and evidence
- docs/CHAT_LIFECYCLE_CROSS_APP_AUDIT_20261013.md — cross-app audit limits
- docs/ORCA_WORKER_LIFECYCLE_V1_20261013.md — independent worker ownership
- docs/WORK_TERMINAL_RECOVERY_20261016.md — live Work safety gates

### REA evidence boundary

The bounded local REA samples identify potential Electron windows and dynamic
IPC registrations, not the products' complete Settings implementations.
The observed source-backed navigation grouping in Orca and measured visual
density in Claude's local CSS are design references only. Do not attribute
our visible copy, UI source, animation or safety behavior to proprietary
Claude/Codex software.

## Acceptance gates

1. User Settings displays two normal rows + an unobtrusive advanced link;
   no diagnostics/identity descriptions appear by default.
2. Models/Accounts displays Codex + API Key; login, model selection, Save,
   advanced route expansion and Clear confirmation remain usable.
3. Responsive dialogs fit 390px; keyboard Esc and focus behavior work.
4. Opening/closing Settings does not create terminals, invoke paid inference,
   write /studio/chat/config, or mutate Runtime Task events.
5. With an owned Work PTY already open, navigation and appearance changes
   preserve its exact terminal ID and running state.
6. Switching from Work to Models/Accounts and back does not reopen Settings
   unexpectedly or change the selected worktree.
7. The synthetic Chat Send/Stop, real Electron Chat→Work and frontend/Python
   regressions must continue to pass.

## Historical V2 acceptance receipt (2026-10-16; superseded below)

- Main Settings was reduced from 4 visible sections to 2 plain controls
  (Appearance, Models & Accounts), plus one unobtrusive Advanced Console link.
  The main dialog height is bounded to 244 CSS px on desktop.
- Models & Accounts was reduced from 5 visible sections to 2 (Codex, API Key);
  the dialog is bounded to 440 CSS px on desktop. Advanced API transport
  settings remain collapsed by default, and the Key is a masked input.
- Real Electron Settings test: PASS. The test kept one owned Work PTY alive
  throughout Settings navigation, checked the same terminal ID afterward,
  confirmed zero Runtime Task event changes and no implicit API config PATCH,
  and closed only that test PTY afterward.
- Browser synthetic Codex Stop and Send tests: PASS. Login status and model
  remain visible on Codex's one screen; simulated responses were persisted to
  SQLite and restored after reload. These are synthetic tests, not proof of
  real paid-model inference.
- 390px mobile: no horizontal overflow; two model tabs and a 530px-tall
  responsive dialog remained usable.
- Advanced Console's native Orca worker panel: PASS with the Orca offline
  fail-closed behavior unchanged.
- Full real Electron Chat→Work test: PASS. Python, frontend build, Ruff and
  Git diff checks ran inside the owned WinPTY; manual Review and reloading the
  same PTY were verified, followed by an explicit release.
- Full Python suite: 355 passing; full frontend suite: 60 passing;
  TypeScript/Vite production build, Ruff and Git whitespace checks: passed.
- PC2 had no running RoAgent Electron window when deployment was checked.
  A single new owned Electron desktop was cold-started after the build.
  The new Python backend on local port 62650 answered /health HTTP 200
  and verified the local Git source checkout. No unrelated provider, Orca
  or Windows Scheduled Task process was terminated.

This document is a developer-agent reference, **not** user-facing Settings
copy and **not** a live model's automatically injected instruction context.
Future coding agents find it through the link in AGENTS.md.

## V3 — official-reference scroll correction (2026-10-16)

The preceding V2 fixed 440px dialog was not a sufficient scroll acceptance
criterion. Its values are historical and superseded by this V3 revision.

### Actual upstream references inspected

- Official public shadcn/ui source checkout: D:/Tools/roagent-settings-official-refs/shadcn-ui,
  upstream HEAD c6bcc12.
- Reviewed source paths:
  apps/v4/registry/bases/radix/blocks/sidebar-13/components/settings-dialog.tsx;
  apps/v4/registry/bases/radix/examples/dialog-example.tsx;
  apps/v4/registry/bases/base/examples/dialog-example.tsx.
- Official Radix UI / Base UI documentation confirmed the same design principle:
  persistent header/footer, one independent native scroll region between them.

RoAgent adopted the layout principle, NOT proprietary Claude/Codex code or fonts.
Its native HTML dialog, own provider auth, and original lavender UI remain.
No new runtime UI dependency was installed.

### Reproduced defect and V3 correction

In a real 990×540 Electron viewport with advanced API options expanded:

| Metric | V2 measured | V3 measured |
|---|---|---|
| Dialog top/bottom | 50 / 490 px | 18 / 522 px |
| Save button bottom | 601 px, clipped | 506 px, visible |
| Scroll UI | implicit Grid scroll and hidden affordance | one explicit role=region viewport |
| Scrollbar | no reserved visible track | 11px, reserved stable gutter |
| Vertical scroll distance | 136px, undiscoverable | 173px, visible |
| Header/footer | embedded in scrolling Grid | separate fixed Grid rows |

Actual cause: implicit Grid stretch + fixed height + overflow:hidden allowed
controls to extend below the dialog even though an interior element had
overflow-y:auto. Simply adding scroll was not enough.

V3 replaced the markup with a three-row main layout: fixed header, focusable
min-height:0 overflow-y:scroll content viewport, and fixed footer containing
Save and conditional Clear Key. The footer does not move on wheel/keyboard
scroll. Advanced transport/URL controls follow the frequently used model and
API Key fields rather than preceding them. Codex omits the otherwise empty
footer. Existing browser-auth confirmations and DPAPI key-clear confirmation
continue to work under the native modal focus system.

### Verified tests and saved screenshots

- ROAGENT_QA_SETTINGS_SCROLL=1 node scripts/qa_electron_chat_work.cjs: PASS
  in 990×540, 390×480 and 320×420 windows; verified scrollbar visibility,
  scroll extent, keyboard PageDown, final field visibility, and Save position.
  A real explicit Save in a disposable backend produced a visible success
  receipt without unexpected configuration or Runtime Task mutation.
- ROAGENT_QA_SETTINGS_CENTER=1: PASS with owned Work PTY preserved.
- Synthetic Codex Stop and Send/SQLite reload: PASS.
- Full real Electron Chat→Work PTY/review/reload/release: PASS.
- Full Python suite: 355 passed; frontend suite: 60 passed; Vite TypeScript
  build, targeted Ruff checks and Git diff checks passed.

Reference screenshots in
D:/Tools/roagent-ui-preview/roagent-electron-chat-work-evidence/:
U00-settings-overflow-before.png (V2);
U02-settings-540-top.png;
U03-settings-540-bottom.png;
U04-settings-mobile-top.png;
U05-settings-mobile-bottom.png;
U06-settings-320-bottom.png;
U07-settings-save-visible.png (V3).

This evidence covers the UI and temporary local backend, not a fresh external
OAuth login or paid-model inference.

## V4 — compact visual polish and hover specificity (2026-10-16)

The user-provided image showed a solid violet Models & Accounts row.
Source review established the cause: the global
`button:hover:not(:disabled)` rule outranked the original settings-specific
`.studio-settings-compact-link:hover` selector. The navigation row was not
meant to be a primary purple action.

- Retained the same two settings, Light/Dark controls, and Advanced Console
  link. Added understated, aligned Lucide icons and a more consistent modal
  header, row spacing, and hit targets.
- Scoped neutral hover states to the navigation row, theme choices, and close
  button; kept focus-visible and aria-pressed behavior.
- The 320px visual capture revealed a spurious body scrollbar caused by a
  roughly 2px content overflow. Row heights were adjusted; the one scroll
  viewport is still available in genuinely short windows.
- The existing model/provider dialog layout, auth ownership, save/clear
  confirmations and bounded provider scrolling were not changed.

Verified: frontend TypeScript/Vite production build, all 60 frontend unit
tests, live isolated Electron Settings test in both themes and at 320px,
and the separate 990×540 / 390×480 / 320×420 provider-scroll test.
The Settings test confirmed no unexpected API configuration change, Runtime
Task event mutation or replacement of its owned Work PTY. The provider-scroll
test kept the Save footer visible and produced no unintended configuration
change. Evidence images: `S01-settings-minimal.png`,
`S01b-settings-soft-hover.png`, `S01c-settings-alternate-theme.png`,
`S05-settings-mobile-refined.png` and `U02`–`U07` under
`D:/Tools/roagent-ui-preview/roagent-electron-chat-work-evidence/`.

The actual RoAgent Electron owner passed the existing zero-session dry-run gate
and was gracefully restarted using
`scripts/restart_roagent_work_safely.ps1 -Apply`. The restart rechecked its
preconditions, confirmed the prior owner exited, and verified the new backend
and Git source root, without terminating unrelated processes. This is not
evidence of fresh external OAuth or paid-model inference.

