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

## Visual direction

Use a restrained operational-console aesthetic, not a generic gradient AI dashboard.

- neutral graphite/stone palette;
- white/near-white workspace surfaces;
- subtle 1px borders;
- 8–12px radii;
- compact 12–14px operational typography;
- system sans for UI, system monospace for ids/data;
- one restrained blue accent for selection/action;
- semantic green/amber/red only for runtime state;
- shadows only for floating/dialog surfaces, not every card;
- dense but breathable spacing;
- visible keyboard focus and 44px minimum primary touch target on narrow screens.

## Layout rules

- Sidebar: 228–252px, persistent desktop, compact mobile.
- Center: min-width 0, scrolls independently.
- Inspector: 300–340px, hidden below tablet width or user-toggleable later.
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
