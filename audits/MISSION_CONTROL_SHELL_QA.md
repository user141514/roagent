# Mission Control Shell — Visual QA

## Scope

Replace the page-long Runtime Inspector presentation with a product-facing Mission Control shell while preserving the existing Runtime API and Runtime Core authority.

Branch at validation: `feat/artifact-runtime-v1`

Design authority: `frontend/DESIGN.md`

Reference inputs:

- `references/frontend/vercel-chatbot` — product shell, sidebar, artifact/workspace composition;
- `references/frontend/shadcn-ui` — neutral component proportions and interaction primitives;
- `references/frontend/assistant-ui` — agent/thread interaction patterns;
- `references/frontend/tool-ui` — structured machine action/result presentation;
- `references/frontend/refine` — dense operational inspector patterns.

## Invariant

The refactor is presentation-only.

Runtime Core remains authoritative for lifecycle, durable Task/Goal/Artifact/Topic state, delivery state, receipts and evidence. The browser owns only local presentation state such as active workspace, selected ids and input drafts.

## Desktop shell

A disposable schema-v3 Runtime API and Vite Mission Control were launched on localhost.

Observed effective browser viewport: approximately `1140 × 720` CSS pixels.

Measured shell columns:

```text
left sidebar:       236 px
center workspace:   ~592 px
right inspector:    312 px
horizontal overflow: none
```

Desktop QA covered:

- Overview
- Goals
- Tasks
- Artifacts
- Channels

Observed behavior:

1. Persistent left navigation presents the beginner-facing product model.
2. Only one domain workspace renders in the center at a time.
3. Raw authoritative projections are secondary in the right inspector rather than the main interface.
4. Goals use intent + acceptance + Task list/detail composition.
5. Tasks use state badge + action/recovery surface rather than raw JSON.
6. Artifacts use register/inspect/reference list composition.
7. Channels use topic/action/detail composition with subscriptions/delivery drill-down.
8. No tested view had horizontal overflow.
9. No Vite error overlay appeared.

## Narrow-layout QA

Observed effective browser viewport: approximately `628 × 880` CSS pixels.

The first narrow-layout run exposed one real responsive bug: desktop `.mission-nav-item { width: 100% }` caused every flex navigation item to consume the full navigation row.

The mobile rule was corrected to `width: auto`.

After correction:

```text
navigation item widths: 98, 77, 76, 94, 96, 82 px
all 6 workspace items visible in the navigation strip
right inspector: hidden
horizontal overflow: none
Vite error overlay: false
browser runtime/log issues captured: 0
```

The Task workspace reduced to a single-column action/detail surface and retained usable control sizing.

## Engineering gates

After the final responsive correction:

- strict TypeScript typecheck: passed;
- Vite production build: passed;
- transformed modules: 19;
- `git diff --check`: clean.

## Result

**PASS** — the frontend now uses the previously selected mature product-shell references instead of extending the temporary page-long Runtime Inspector. The browser presentation changed substantially while the Runtime API and state-ownership boundary remained unchanged.
