# RoAgent Work Dock — compact Chat → Work inspector (2026-10-18)

## Problem observed in the user's actual screenshot

The previous Work interface reserved a large, always-expanded upper strip for Chat source, two Sub records, tools, long messages, conversation IDs and runtime disclaimers. Even with a 240px scroll cap, the result forced the usable terminal below a large header. The user specifically asked for a collapsible inspector, or placement below / alongside the terminal, like a VS Code terminal workbench.

## Minimal implementation

- `frontend/src/components/terminal-workspace.tsx`: Work handoff is now a **default-collapsed, single-line status bar** with source title, state and preserved explicit operator actions. The bar always remains visible. A labelled “详情” / “收起” toggle opens a **right-aligned overlay inspector**. It does not create a new terminal or move terminal ownership.
- The inspector alone contains the full Chat goal, complete expandable conversation/turn IDs, persisted Sub execution events and tool evidence, original task text, the local Work review note, and any review editor. No source evidence was deleted or reclassified.
- `frontend/src/terminal-workspace.css`: handoff consumes a **fixed 44px grid row**, rather than an `auto` row with a 240px transcript. The inspector is absolutely positioned on the right, with independent scroll and bounded viewport height; it never participates in the terminal grid. CSS has a 390px-width responsive layout without horizontal overflow.
- Operator permission gates remain unchanged: `prepared` requires explicit “创建交接终端” confirmation; `attached` can open the review editor; `reviewed` stays immutable. Opening details does not issue any API mutation. Clicking “记录人工验收” automatically opens its source inspector so the form is never inaccessible. A new worktree / handoff identity closes the inspector and discards only a *local, unsubmitted* review draft.
- Keyboard/a11y: the details toggle has `aria-expanded`, a labelled panel, a close button, and Escape-to-close returning focus to the details toggle. These are presentation-only actions.
- The native QA controllers (`scripts/qa_native_chat_desktop.cjs`, `qa_live_roagent_desktop.cjs`, `qa_electron_chat_work.cjs`) were updated so future verifications distinguish the **compact bar's authoritative current state** from explicitly opened evidence. Do not rerun previous paid-model tests merely because the test selectors changed.

## Red→Green evidence

**RED first**: isolated real Electron/React/FastAPI test expected a compact toggle and failed with `UI timeout Boolean(document.querySelector(".studio-work-handoff-toggle"))`, after capturing the oversized original UI. Preserved under:

`D:/Tools/roagent-ui-preview/roagent-work-dock-20261018/red/`.

**GREEN**: a clean standalone Electron fixture using an isolated SQLite store and a local HTTP model simulator exercised **actual pointer clicks**, source/turn binding, 2 recorded child receipts, first confirm/cancel, second terminal confirm/cancel, one real PowerShell PTY, stable request-ID replay, rejected conflicting replay, network disconnect/reload and owner-only cleanup.

Test now requires:
- Collapsed Work handoff **<=54px** and original Chat task summary readable in its single-line bar.
- Right-side source inspector is absent until the user asks for it; opening it does not change terminal grid height beyond 1px and does not run any command.
- Sub counts and source provenance are visible inside inspector when explicitly opened.
- ESC closes inspector and restores focus to the toggle; no Work/Task effects.
- At **390×650** width, the compact bar does not hide the action, terminal remains at least 180px, no horizontal overflow, and the bounded inspector stays entirely in viewport while preserving terminal dimensions.
- Clicking “记录人工验收” opens the side inspector/editor. Canceling editing does not persist a `reviewed` status. Collapsing it leaves the exact PTY alive.
- Across lost network and frontend reload, the terminal remains exactly one, Work stays attached and Runtime Core events remain unchanged.

Observed acceptance:

`CHAT_WORK_REAL_ELECTRON_EXPLICIT_HANDOFF=PASS`, `OWNED_TEST_PROCESS_EXITED=true`, `external_model_requests=0`.

Latest screenshots are saved under:

`D:/Tools/roagent-ui-preview/roagent-work-dock-20261018/final/`

with `H01a-work-compact-default.png`, `H01-work-source-sub-evidence-no-terminal.png`, `H01b-work-pending-mobile.png`, `H01c-work-inspector-mobile.png`, `H03a-work-review-inspector-opens.png`, `H03-work-terminal-attached-evidence.png`, `H04-work-recovered-after-network-refresh.png`. The RED and earlier GREEN evidence remains available, unmodified.

## Final regression

- TypeScript/Vite production frontend build: **PASS**, after the last UI/focus/identity change.
- Real isolated Electron/FastAPI/PowerShell Chat→Work path: **PASS**, after the last UI/focus/identity change. Ten screenshots saved under `final/`, and the owned test PTY exited cleanly.
- Frontend Node test suite: **103 passed**, zero failures.
- Focused Python WorkHandoffs + LocalTerminalManager suite: **18 passed** (one pre-existing Starlette/httpx deprecation warning).
- Native QA scripts' JavaScript syntax and `git diff --check`: **PASS**.
- No paid model inference, no production Task mutation, and no user-owned terminal input during this UX work.

## Deployment boundary

The user’s normal RoAgent desktop has **one running PowerShell** with unknown owner, observed ID `term_3b4600f0d3be46bd84044a2e6e3eb143`, so no restart, forced reload, terminal release, or production API write is authorized here. The **frontend distribution has been rebuilt in the source checkout**; the existing Electron renderer may still have the old JavaScript in memory until a safe UI reload. Do not claim a real user visibly saw the new bar unless the live renderer has been reloaded and observed. Backend and Runtime Core code were not changed.

Any new inspection must first re-identify the live desktop and its terminal ownership. Preserve all dirty worktree content and the formal DeepSeek Chat/Sub/Work completion evidence in `docs/ROAGENT_FORMAL_USER_JOURNEY_ACCEPTANCE_20261017.md`. No extra paid model request was necessary.
