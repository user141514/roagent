# RoAgent Mission Control — Design Baseline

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

**Azure Constructivism / 蔚蓝构成主义** is the active direction for Mission
Control: a modern operational console expressed through architectural geometry
rather than an imitation Soviet poster or a generic AI gradient dashboard.

- **Palette:** brilliant azure `#146DE8`, structural cobalt `#0757BF`,
  ink navy `#102E57`, ice blue `#EAF4FF`, and pure white `#FFFFFF`.
  Off-white technical surfaces and fine blue blueprint lines give space depth.
- **Composition:** asymmetric poster-like Overview; precise aligned grids and
  legible list/detail workspaces; large type contrasted with small index numbers
  and annotation rules; circles, arcs, perpendicular rules and selective slanted
  planes are meaningful compositional elements.
- **Hierarchy:** azure/white masthead and navigation, white task surfaces, ice
  diagnostic Inspector. Use deliberate 1–2px structural borders, not layers of
  generic glass or glow. Prefer 6–12px radii over uniformly pill-shaped cards.
- **Typography:** Chinese-first bold display type with planned line breaks,
  English as quiet bilingual technical captions, monospace for IDs/numbers.
  Ordinary controls remain compact and readable; no text clipped for artwork.
- **Interaction:** clear blue selection/focus, restrained hover motion,
  minimum 44px primary touch targets at narrow widths, reduced-motion support.
  True success stays green, cancelling remains amber, failure red, and terminal
  `cancelled` uses a separate neutral treatment rather than success green.
  Consequential Cancel/Abandon controls use amber caution styling without
  changing their Runtime commands.
- **Geometric discipline:** decorative shapes and diagonals must never obscure
  text or overlap controls. Keep contrast high and the active task / error /
  cancellation affordances unmistakable.

The intended feeling is a clean contemporary blueprint + editorial information
poster: expressive in Overview, disciplined when operating Tasks or Channels.
The user-visible goal is quick scanning and safe action, not maximal decoration.

## Open-source visual-system reuse (October 2026)

RoAgent adopts **design patterns, not another framework's product model**.

- **shadcn/ui** (MIT; already vendored under `references/frontend/shadcn-ui`):
  preserve its emphasis on semantic CSS tokens, restrained radii, tactile focus
  rings, neutral card surfaces, and readable operational controls. The RoAgent
  frontend remains React + existing CSS; do not migrate to Tailwind/Radix merely
  to obtain visual styling.
- **Lucide React** (ISC): use its consistent stroke icon family for the six
  workspace navigation entries, refresh action, and Overview shortcuts.
  Decorative icons must remain `aria-hidden` and never replace visible labels.
- **Base UI** (MIT) is a candidate for future complex accessible popovers and
  comboboxes; do not install it unless an actual interaction requirement exists.
- **Motion** (MIT) remains optional. Prefer native CSS for small hover/refresh
  feedback, and honor `prefers-reduced-motion`.

The canonical azure/white palette and structural rules are in
`frontend/src/styles.css`. The pale navigation index is visually distinct
from the bright center canvas; the Inspector is a quieter ice-blue technical
layer. Domain accents stay within the azure/cyan family and never fabricate
Task/Agent/Runtime status. The Overview headline is line-broken in
`ui-copy.ts` solely for editorial composition.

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

## Workspace responsibilities

### Overview
Runtime health, current product model, shortcuts. No raw protocol dump.

### Goals
Create/inspect Goal, show acceptance criteria and bound Tasks.

### Tasks
Inspect Task, state badge, Run/Cancel/Recovery actions, Artifact references.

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
