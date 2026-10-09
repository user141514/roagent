# RoAgent Frontend Open-Source Visual Refresh — 2026-10-09

Status: **PASS / ON_PLAN — implementation, real browser QA, and independent read-only OMP review complete.**
Baseline HEAD: `5216713 fix(launcher): reject stale runtime API contracts`.
Workspace: `E:\roagent`, `feat/mission-control-bilingual-v2`.
Authority: `frontend/DESIGN.md`. Presentation-only update.

## Claim / invariant

Improve the actual Mission Control visual hierarchy and component consistency while preserving all six workspace flows. Runtime Core remains the only durable authority; UI does not accept lifecycle transitions or infer resource/Task state. No API, generated client, process/Watchdog or Electron changes.

## Open-source candidates and choice

- **shadcn/ui**, MIT, https://github.com/shadcn-ui/ui: existing local read-only reference. Adopt semantic tokens, consistent surface/radius/focus patterns and dashboard navigation proportion without migrating the existing React/Vite/CSS app to Tailwind/Radix.
- **Lucide**, ISC and selected legacy icons MIT, https://github.com/lucide-icons/lucide: **installed** `lucide-react`. Use consistent stroke-based icons in navigation, explicit Refresh and Overview shortcuts. Icons are `aria-hidden`, all text labels remain visible.
- **Base UI**, MIT, https://base-ui.com/: valuable for future complex popovers/comboboxes but unnecessary for this pure presentation slice.
- **Motion**, MIT, https://motion.dev/: unnecessary dependency for current low-complexity interactions; use native CSS and reduce motion when requested.
- **Origin UI**, MIT legacy snapshot (parent coss repository contains mixed AGPL/MIT paths): reference only; no code copied or package added.

Dependencies changed only for Lucide; npm audit yielded **0 vulnerabilities**.

## Changes

1. Shell: graphite/ink sidebar with coherent selection rail, improved active/hover icon contrast, distinct warm-white canvas and pale diagnostic inspector. Header controls and health chips use consistent spacing, focus/affordance hierarchy.
2. Sidebar and cards: manually maintained SVG icon implementations replaced with Lucide. Overview navigation cards have domain-colored icon tiles and a consistent semantic visual hierarchy.
3. Overview: edited light editorial headline surface alongside a refined dark RUNTIME system-art panel; semantic Chinese headline line breaks remain authored through the existing `ui-copy.ts` layer, English remains secondary.
4. Domain headings, cards and empty states: corrected neutral surfaces, radius, border, shadow, and muted typography treatment.
5. Responsive behavior: 390px and 320px mobile nav and Refresh are both 44px minimum touch targets; nav scroll remains within the sidebar. At a 1081px edge case, the three-column shell previously squeezed the Overview heading and four shortcut cards despite zero document overflow. The Inspector break was moved from 1080 to **1240px**; center content remains operable while Inspector continues to appear on wide layouts.
6. Regression root cause: old CSS `.runtime-chip > span` styled **both** the status dot and `BilingualLabel` outer span, forcing its text wrapper to 6px. Scope the selector to `:first-child` in default/success/failure styles. Desktop chip measured about **45px** before and **154px** after, with text overflow eliminated. This is a selector/ownership correction rather than another min-width symptom patch.

## Real browser visual acceptance

Used a clean, **headless Microsoft Edge** instance via Playwright against the existing local Runtime `http://127.0.0.1:8000/`; clicked all six real React workspaces at final viewports **1440, 1241, 1240, 1081, 900, 390 and 320px** (**42 combinations**), including both sides of the Inspector breakpoint.

Across all combinations:

- document horizontal overflow **0px**;
- navigation active view identity correct for each of six panels;
- runtime chip internal text overflow **0px**;
- Overview hero/system-art overlap **0px²**;
- Vite error overlay absent;
- page/console errors **0**;
- local application HTTP errors **0**;
- Inspector visible at 1440/1241px and hidden at 1240/1081/900/390/320px;
- mobile (390px and 320px) primary navigation and Refresh hit areas both **44px**.

Read-only UI navigation only: no Task mutation, no URL registration, no backend restart, no Watchdog work.

## Build/test gates

- `npm --prefix frontend run typecheck`: PASS
- `npm --prefix frontend run build`: PASS
- `npm --prefix frontend test`: **36 passed**
- `npm --prefix frontend audit --audit-level=high`: **0 vulnerabilities**
- `uv run pytest -q`: **214 passed**, only existing Starlette/httpx deprecation warning
- `uv run ruff check .`: PASS
- `git diff --check`: PASS

## Independent review

Read-only **OMP** reviewer used read/grep/glob only; no shell or file mutation. Reviewer verdict: **PASS / ON_PLAN**. It confirmed render-only ownership boundaries, hidden decorative icons, unchanged operator state semantics, focus/reduced-motion rules and narrowly scoped status-indicator CSS. This review was static only; browser and test results above are independent executor measurements rather than claims of tests rerun by the reviewer.

## Ownership boundary

Package/CSS/React changes stay in `frontend/`. No work on Runtime Core, API, OpenAPI, ResourceClaim, Task lifecycle, evidence, Watchdog, Sidecar, or Electron. All original user actions remain available in their existing workspaces. Visual colors and animation are presentation-only, not durable truth or an execution signal.
