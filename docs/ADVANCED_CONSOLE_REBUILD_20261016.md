# RoAgent Advanced Console — Operational Workbench rebuild (2026-10-16)

> Historical V1 iteration, now **superseded** by the read-only three-board
> Observation Console. Active product contract:
> `docs/OBSERVATION_CONSOLE_V1_20261016.md`.


## User goal

Replace the cluttered Advanced Console UI while retaining all seven existing
operations and the Runtime Core ownership model. This is a presentation and
information-architecture rebuild, not permission to reset the dirty repository
or to change task execution semantics.

Target: `E:/roagent`, branch `feat/mission-control-bilingual-v2`,
HEAD at inspection: `5975a5d`. Unrelated modifications and untracked work
existed before this change and must be preserved.

## Problem proved in source and Electron

The old screen permanently displayed seven equally weighted navigation entries,
a center page containing large decorative blocks and dense forms, and a right
Inspector showing raw JSON. At 1360x900 it took three columns even when no
inspection was being performed.

Source owners:
- `frontend/src/components/mission-shell.tsx` — console shell, navigation,
  theme toggle, refresh, return to Studio.
- `frontend/src/App.tsx` — Runtime projections, command handlers and page
  content. Do not move command acceptance authority to the UI.
- `frontend/src/components/orchestration-workbench.tsx` — external Orca
  observations, Runtime worktrees and lifecycle diagnostic controls.
- `frontend/src/console-layout.css` — NEW single owning layer for the rebuilt
  console shell, panels and responsive navigation.
- `frontend/src/console-overview.css` and
  `frontend/src/components/console-overview.tsx` — NEW operational overview.
- `frontend/src/styles.css` and `frontend/src/claude-theme.css` retain legacy
  inner-page styles and theme variables; they are not independently authoritative
  over the new shell. A future consolidation must preserve live behavior.

## New information architecture

- WORK / 工作: Overview, Tasks, Workbench.
- RESOURCES / 资源: Goals, Artifacts.
- DIAGNOSTICS / 诊断: Channels, Events.
- Center canvas: only the selected page, with its own native scroll area.
- State Inspector: CLOSED by default, opened from the topbar as a native modal
  side drawer (Escape/close supported). Raw Runtime JSON remains available
  without taking permanent page width.
- Narrow screen: explicit menu button and closable mobile side panel instead of
  forcing seven wide horizontal navigation controls.
- Overview: verified Runtime counters (with unknown values shown as em dash),
  three direct operator entry points, concise Runtime status.
- Workbench: worktree selection and execution context before extra diagnostic
  surfaces. Orca lifecycle/protocol/readiness cards remain mounted but are
  visually collapsed in Advanced Diagnostics until requested.
- Tasks: preserve the provisioning and execution flow; remove only the large
  non-operational orbital art. Other pages preserve their existing forms and
  existing event/API handlers. Headers and card hierarchy use restrained Studio
  lavender/ink tokens.

## Correctness invariants

1. The UI accepts no Task, ResourceClaim, Agent or Command lifecycle transition.
   It only observes the existing Runtime Core projections and invokes existing
   explicit handlers.
2. All seven pages and their existing controls remain reachable. Inspector and
   Orca lifecycle diagnostics are not deleted.
3. Opening/navigation/theme/Inspector do not write Chat API settings or Runtime
   Task events and do not create/replace any Work terminal.
4. Native Inspector focus, close, keyboard Escape, independent scroll, mobile
   navigation and usable narrow widths must be verified in an actual Electron UI.
5. Real Codex authentication, paid model inference and external Orca worker
   operations are not established by these UI tests.

## Verification (local isolated Electron)

- RED baseline: `ROAGENT_QA_ADVANCED_CONSOLE=1` failed with
  `groups=0`, no grouped `data-view` navigation and
  `canvasScroll=visible`. The baseline was captured during the RED run;
  subsequent runs reused the original screenshot name, so only the recorded
  metrics and the user-provided original UI screenshot are baseline evidence.
- GREEN: same test PASS after rebuild, all seven route selections, native
  Inspector opening/Escape, theme roundtrip, independent canvas scroll,
  990px responsive geometry and 390px mobile drawer; no horizontal overflow.
  Returned to Studio without modifying Runtime Task ledger or Chat config.
- `ROAGENT_QA_WORKER_PANEL=1`: PASS with the lifecycle panel opened from
  collapsed Advanced Diagnostics. Orca-offline state remained fail-closed;
  read-only scan did not mutate Task events.
- `ROAGENT_QA_SETTINGS_CENTER=1`: PASS; existing Settings/Models and Accounts
  interactions and safe Work terminal lifecycle preserved.
- `npm --prefix frontend run build`: PASS, TypeScript + Vite.
- `npm --prefix frontend test`: 60/60 PASS.

All screenshot evidence is on PC2 at
`D:/Tools/roagent-ui-preview/roagent-electron-chat-work-evidence/`:
`C00` (test entry, current build), `C01`, `C01b`, `C02`, `C03`, `C04`, `C05`, `C06`,
`L01`, and `S01`-`S05`.

## Scope boundary and remaining debt

This replaces the *visible shell and overview* and the Workbench's default
information order; it does not rewrite every form, API route or stateful
handler within the 3,000+ line `App.tsx`. Such a replacement would risk
breaking proven runtime command invariants without adding UX value.
Legacy CSS for inner page elements remains intentionally supported.
Code consolidation and further simplification of Tasks/Channels detailed forms
may be performed separately once actual workflow evidence warrants it.

## Installed desktop receipt

The existing `scripts/restart_roagent_work_safely.ps1` returned
`VERIFIED_OWNER_AND_ZERO_ACTIVE_SESSIONS=true` in dry-run and again on
`-Apply`. The old owner exited gracefully. The restarted owner verified its
backend on local port 56724 and the checked-out Git source root; unrelated
processes were not terminated. This proves restart and backend identity,
while the isolated Electron QA supplies user-interface behavior evidence.
