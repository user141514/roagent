# RoAgent Mission Control — Design Baseline

> **Current user decision (2026-10-16):** The seven-section Advanced Console
> described below is now historical. The actual entry surface is the read-only
> three-board Observation Console: Timeline / Facts / event-based Graph.
> Execution remains in Studio. See `docs/OBSERVATION_CONSOLE_V1_20261016.md`.
> Do not restore Workbench, Task provisioning, and raw JSON inspectors as
> default observer navigation without an explicit product decision.

Status: active frontend authority for the Mission Control shell.

## Reference responsibilities

The local reference projects remain read-only inputs:

- `references/frontend/vercel-chatbot`
  - product shell, collapsible sidebar, history/workspace hierarchy, artifact/workspace split;
- `references/frontend/shadcn-ui`
  - component proportions, neutral tokens, border/radius/focus/destructive semantics;
- `references/frontend/assistant-ui`
  - agent/thread/interrupt interaction patterns;
- `references/frontend/tool-ui`
  - structured actions, approvals, results and machine-readable work surfaces;
- `references/frontend/refine`
  - dense list/detail and inspector patterns for operational state.

Do not copy their product models. RoAgent keeps its own runtime authority and domain model.

## Product information architecture

Desktop shell:

```text
┌──────────────┬──────────────────────────────────┬──────────────────┐
│ LEFT         │ CENTER                           │ RIGHT            │
│              │                                  │                  │
│ Mission      │ active workspace                 │ Inspector        │
│ Control      │                                  │                  │
│              │ Goal / Task / Channel / Artifact │ authoritative    │
│ Goals        │ actions + readable projections   │ runtime state    │
│ Tasks        │                                  │                  │
│ Artifacts    │ timeline/list/detail             │ raw projection   │
│ Channels     │                                  │ receipts/errors  │
│ Events       │                                  │ health           │
├──────────────┴──────────────────────────────────┴──────────────────┤
│ Optional terminal / raw logs — future drill-down                  │
└────────────────────────────────────────────────────────────────────┘
```

The current page-long Runtime Inspector is deprecated as the product shell.

## State ownership invariant

Runtime Core remains the sole authority for durable state.

The browser may own only local presentation state:

- active workspace/tab,
- selected object id,
- collapsed/expanded panels,
- local input drafts,
- transient request progress/error messages.

The browser must not independently own or infer:

- Task lifecycle,
- Goal completion,
- Agent lifecycle,
- Resource ownership,
- lease/liveness truth,
- delivery truth,
- Artifact existence/content truth.

Every durable projection is read from the generated Runtime API client.

## Progressive disclosure

Default product surfaces show:

- human-readable title/name,
- authoritative state,
- important relationships,
- the next legal operator action.

Protocol details belong in the right inspector:

- ids,
- incarnation,
- command receipts,
- raw JSON,
- evidence ids,
- policy metadata,
- timestamps.

Never place a raw JSON block as the primary center-workspace experience.

## Language direction

Mission Control is bilingual by design.

Default beginner-facing presentation:

- core navigation, product-object names, state labels and primary actions use
  Chinese as the primary label with concise English as a secondary label;
- examples: `目标 / Goals`, `任务 / Tasks`, `运行 / Run`,
  `恢复 / Recover`;
- longer help copy does not mechanically duplicate every sentence in both
  languages; it may follow the selected reading language to preserve hierarchy;
- future language preference may expose `中文 / English / 双语`, but all new
  product strings must be authored through a bilingual-ready string layer rather
  than hard-coded into business components;
- language preference is presentation state only and never affects Runtime Core
  identity, commands, evidence or lifecycle semantics.

## Visual direction

**Lavender Ink Studio** is the current design direction (refined 2026-10-16).
It builds upon the locally studied Claude/Codex desktop layout patterns, but
uses an original purple watercolor RoAgent mark, own interaction design and
OFL-licensed fonts. The Runtime product model is unchanged. Earlier Azure
Constructivism and warm-Clay styling remain historical experiments.

- **Palette:** lavender-white #FBFAFF, sidebar #F5F2FC, lilac borders
  #E9E3F2, ink #221936, and violet brand #7446C8. Dark mode keeps the
  existing independent state colors, using soft violet #B18CF7 for actions.
  Focus rings are violet and never imply an authoritative Task state.
- **Composition:** quiet editorial hero, modest white work surfaces, subtle
  shadow and hairline borders. No blueprint grids, decorative orbit rings,
  saturated blue blocks or repeated color stripes. The three-column shell,
  center workspaces and diagnostic Inspector remain structurally unchanged.
- **Component geometry:** default radii roughly 6px, composer/large panels
  12px, compact navigation controls, and clear 44px mobile touch areas. Respect
  compact/comfortable density where relevant; do not use universal pill cards.
- **Typography:** OFL-licensed DM Sans Variable for Latin UI and Fraunces
  Variable for the English brand. Only the Chinese welcome heading uses an
  installed-system KaiTi brush-serif stack (with STKaiti/Noto Serif fallback);
  everyday Chinese body and controls remain system sans for reading speed.
  Source identifiers remain monospace. No font files are copied or bundled
  from Claude, Codex or Windows.
- **Mark:** three custom filled, tapered ink ribbons with hairline entry/exit
  curves replace the previous overlapping-petal symbol. Static welcome wash
  may use one low-octave paper texture; animated/compact marks use only cheap
  transforms/opacity. Always honor reduced motion. Keep the visible selection
  stroke and focus affordance independent of the decorative brush mark.
- **State semantics:** active navigation uses subtle lavender selection;
  actual Running uses informational blue, Success green, Cancelling
  amber, Failed red, and Cancelled neutral. Consequential actions retain their
  existing Runtime commands, amber caution styling, and visible focus states.
- **Theme:** a local, persisted light/dark UI preference modifies presentation
  only; no Runtime Core command, inventory, receipt or Task lifecycle is changed.
  Reduced motion and keyboard navigation remain first-class requirements.

The user's intended effect is a calm, premium AI-workspace visual language
with reliable operational density, not a clone of Claude's product interface.

## Open-source visual-system reuse (October 2026)

RoAgent adopts **design patterns, not another framework's product model**.

- **shadcn/ui** (MIT; already vendored under `references/frontend/shadcn-ui`):
  preserve its emphasis on semantic CSS tokens, restrained radii, tactile focus
  rings, neutral card surfaces, and readable operational controls. The RoAgent
  frontend remains React + existing CSS; do not migrate to Tailwind/Radix merely
  to obtain visual styling.
- **Lucide React** (ISC): use its consistent stroke icon family for the seven
  workspace navigation entries, refresh action, and Overview shortcuts.
  Decorative icons must remain `aria-hidden` and never replace visible labels.
- **Base UI** (MIT) is a candidate for future complex accessible popovers and
  comboboxes; do not install it unless an actual interaction requirement exists.
- **Motion** (MIT) remains optional. Prefer native CSS for small hover/refresh
  feedback, and honor `prefers-reduced-motion`.

The source of truth for the updated visual styling is
`frontend/src/claude-theme.css` and `frontend/src/watercolor-motion.css`,
imported after the baseline `styles.css`. RoAgent-specific CSS variables and accessibility rules remain
the interface; a reviewable late cascade layer replaces the former azure
geometry without touching any Runtime behavior. The original Claude CSS study remains at
`D:\\Tools\\claude-style-study\\CLAUDE_DESIGN_EVIDENCE_20261012.md`.
The 2026-10-16 REA limitations, icon geometry and real Electron acceptance
are recorded in `docs/REA_CALLIGRAPHY_UI_AUDIT_20261016.md`.
The Overview headline remains line-broken in `ui-copy.ts` for composition.

Prevent a prior regression: `.runtime-chip > span` inadvertently styled both the
status dot and the bilingual text wrapper. Any compact status indicator must
style **only its dedicated indicator**, not an arbitrary descendant `span`.

## Layout rules

- Sidebar: 228–252px, persistent desktop, compact mobile.
- Center: min-width 0, scrolls independently.
- Inspector: 300–340px, hidden at or below 1240px while the 3-column
  layout would otherwise squeeze the central workspace; prioritize operable
  list/detail widths over keeping a nominal desktop inspector visible.
- Header/topbar: 52–60px, contains current workspace title and runtime health.
- Avoid full-width forms. Put commands in compact action panels.
- Use list/detail composition instead of stacked sections.

## Default Studio shell (2026-10-12)

The user-visible default is Studio, documented by docs/STUDIO_SHELL_V1.md:
- left: Project → Worktree tree from source-marked Orca/Git/Runtime observations;
- center/right: Chat or Work, switched with a compact two-choice control;
- Chat: SQLite-backed conversations and explicit Provider selection (API Key
  route or active Codex CLI; legacy OMP history remains read-only in Studio).
  Codex credentials remain owned by Codex, and a selected model is pinned per
  new conversation. Stop requires the owned terminal event, not merely an ACK;
  UNKNOWN is never automatically resent. Chat does not grant a Worktree Task claim;
- Work: Orca-inspired real Windows PTY session manager with tab switching,
  input, resize, rename, split panes and explicit close. Native shell creation
  does not require creating a Runtime Task or visiting the old provision form;
- Settings is deliberately small: appearance and models/accounts are the
  only normal choices; Advanced Console is a subdued footer action. The
  model dialog has just two destinations, Codex and API Key. Codex account
  and model stay together; uncommon API route/transport fields remain
  collapsed until requested. The technical truth and safety details are
  in the AI-facing docs, not on the user Settings screen. Provider login,
  model binding, API Key encryption and destructive confirmation behaviors
  remain unchanged. See docs/SETTINGS_CENTER_REDESIGN_20261016.md;
- all former Mission Control sections remain via Advanced Console; return to
  Studio does not alter any Runtime Task or ResourceClaim.
- Electron 44.7.0 is the desktop host; private Python Runtime, Windows PTYs,
  React dialogs and Chat-to-Work handoff are owned and independently verified.
  See docs/ELECTRON_CHAT_WORK_V1_20261013.md. A native Electron window is
  not evidence of a successful paid Codex Chat model response.

The default Studio presentation uses authored CSS in frontend/src/studio-shell.css
and frontend/src/terminal-workspace.css, imported after the warm design theme.
The terminal itself is rendered by MIT-licensed xterm.js with Windows pywinpty.
Avoid reintroducing the seven-section navigation or JSON Inspector to the
default shell. No commercial UI code, proprietary fonts, account data or
private conversation archives are bundled.

## Workspace responsibilities (Advanced Console)


### Overview
Runtime health, current product model, shortcuts. No raw protocol dump.

### Goals
Create/inspect Goal, show acceptance criteria and bound Tasks.

### Tasks
Inspect Task, state badge, Run/Cancel/Recovery actions, Artifact references.

### Workbench
Read-only multi-agent work organization: Runtime Core's known worktree inventory,
active ResourceClaim and Task/Agent projections; Orca's bounded external Project,
Worktree (including parent-child lineage) and Terminal count observations.
The sources are visibly separated and never grant cross-system ownership.
No arbitrary external process/Worktree ownership is granted. A narrow
Orca worker-cleanup integration now calls native worker-release only when
resource identity and settled worker state are proven, after a five-minute
grace period. It never kills arbitrary PIDs. See
`docs/ORCA_WORKER_LIFECYCLE_V1_20261013.md`. The original workbench
composition and Orca-sub gates remain in `docs/WORKBENCH_ORCA_SUB_V0.md`.

### Artifacts
Register/inspect durable output references and Task relation.

### Channels
Topic policy, subscriptions, publish, retained messages, pending deliveries.

### Events
Timeline/list view. Aggregate filter. Raw event payload stays secondary.

## Acceptance for shell v1

1. Existing Runtime API behavior is preserved.
2. All existing Goal/Task/Artifact/Channel/Event actions remain reachable.
3. Center workspace never renders all domains at once.
4. Raw JSON is moved to the diagnostic inspector rather than being the main UI.
5. Runtime Core remains the only authority.
6. TypeScript typecheck and Vite production build pass.
7. Real browser visual QA verifies desktop layout, responsive behavior and clean console.
