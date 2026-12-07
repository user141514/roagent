# RoAgent calligraphic interface: evidence and acceptance (PC2, 2026-10-16)

## User goal and scope

The user asked to bring RoAgent closer to the visual maturity of Codex, Claude
and Orca, with a specifically more **calligraphic** mark and thinner, less
mechanical linework. The existing purple watercolor identity remains an
original RoAgent design. This change is a **presentation-only slice**:
no Runtime Core, provider identity, browser authentication, Work terminal
ownership or Task transition has been modified.

Authoritative checkout: `E:/roagent`, branch
`feat/mission-control-bilingual-v2`, base HEAD
`5975a5db550e016000f80015b6b428528aea30c8`.
The dirty worktree was preserved; no reset, rebase, merge or push.

## Evidence from local products, and what REA does not establish

### Claude Desktop study

A prior read-only study of installed Claude Desktop
`app-2.16120.0` reviewed its real packaged CSS and measured:
6/8 px baseline radii, 12/14 px composer radii, distinct
neutral-surface/brand/focus tokens, and 60/200/450 ms motion scales.
Source observations are in
`D:/Tools/claude-style-study/CLAUDE_DESIGN_EVIDENCE_20261012.md`.

On 2026-10-16, the bounded extracted local JavaScript sample was reanalyzed
using `rea analyze-javascript-application`, Evidence SHA-256
`85b8d9f1043128c4bfb01058dd0cd3dae54207846337902a46910bf7dba071a1`.
It recovered 11 window candidates and 8 dynamic IPC operations, with zero
literal channel pairs. **This does not prove Claude's runtime animation,
letterform rendering, actual IPC authorization, or complete source.**
The whole app bundle has separately reported unpacked artifact-integrity
contradictions. No Anthropic fonts, paths or proprietary implementation
were imported into RoAgent.

### Codex Desktop study

The bounded Codex Desktop JavaScript sample produced Evidence SHA-256
`e46eb058a728b30f5f0344f4da8386d86bc13e6184c536fa25e29b156256e340`.
REA recovered 5 window candidates and 17 dynamic IPC operations. Channel
pairing is unresolved; no claim is made that the app's UI brushes,
rendering algorithms, or process ownership were reconstructed.
Codex remains an interaction and operator-control reference, not a code asset.

### Orca reference

The Orca source-based lifetime model (native terminal ownership, session
attachment, release, and durable receipt) continues to be tracked in
`docs/ORCA_WORKER_LIFECYCLE_V1_20261013.md`. No worker-control
changes were made in this visual slice.

**Design inference, not reverse-engineered vendor code:** use restrained
surface density, compact controls, independent focus semantics, and
responsive animations. A flowing mark needs pressure-shaped geometry:
narrow entry → fuller belly → narrow exit. Copying a mature product's icon
is neither necessary nor evidence-based.

## Why the old mark failed

The former WatercolorMark used five broad overlapping filled shapes,
a central dark blob and a fine highlight. Although it looked like watercolor,
it communicated a flower/coin silhouette instead of brush motion. Fraunces
handled Latin display text, but the Chinese hero heading silently fell
through to the system sans; therefore the largest text had little ink
contrast or calligraphic structure.

## Actual implementation

- `frontend/src/components/watercolor-mark.tsx` now contains **three original,
  tapered Bézier ink ribbons**, four low-opacity hairline transitions,
  a brush-tail flick, and two translucent washes. The geometry establishes
  positive/negative space without a thick enclosing contour.
- Only the **large static welcome mark** uses a bounded single-octave
  SVG paper-grain displacement. Compact, active assistant avatars contain
  **no feTurbulence**. Animated generation uses CSS transforms and opacity;
  no continuously recomputed noise filters.
- `frontend/src/watercolor-motion.css` keeps a slow 3.5-second breathing
  movement and subtle ink highlights, respects
  `prefers-reduced-motion: reduce`, and softens composer, card and divider
  treatments without removing visible focus states.
- `frontend/src/claude-theme.css` adds a dedicated
  `--ro-font-calligraphy` stack preferring the installed Windows `KaiTi`.
  Only the large Chinese welcome heading uses it. Ordinary text remains
  DM Sans / system sans; the English RoAgent brand still uses Fraunces.
  The original font files on the machine are neither copied nor distributed.
- The icon retains an accessible image label and the exact existing
  public `WatercolorMark` component signature; send/stop and other
  UI interactions remain unchanged.

## Acceptance evidence

1. Existing untouched frontend baseline: build and **56 tests passed**.
2. After visual changes:
   `npm --prefix frontend run build`: passed.
3. `ROAGENT_QA_SYNTHETIC_CODEX_STOP=1 node scripts/qa_studio_codex.cjs`:
   passed. It verified actual DOM shapes (3 ribbons, 4 hairlines, one
   static large texture), distinct typography, four draft-only starters,
   no horizontal overflow at 390 px, generating animation, reduced-motion
   disabling, cancellation, refreshed history and unchanged Task events.
4. `ROAGENT_QA_CALLIGRAPHY=1 node scripts/qa_electron_chat_work.cjs`:
   passed in the **real Electron host** with isolated backend/state.
   It verified light/dark theme switch, calligraphy DOM, no overflow,
   unchanged Runtime Task event ledger, zero renderer errors and closure
   of the owned localhost UI endpoint.
5. Electron screenshots are in
   `D:/Tools/roagent-ui-preview/roagent-electron-chat-work-evidence/`:
   `V01-calligraphic-electron-light.png` and
   `V02-calligraphic-electron-dark.png`.
   The browser welcome preview is also in the existing isolated QA directory.

No external live model inference was required by this visual test. Earlier
real Codex provider and Chat→Work gates remain separate.

## Next high-leverage boundary

Further UI polish should be judged by readability, stroke economy,
interaction/hover consistency, mobile touch targets and actual visual
evidence—not proximity to a proprietary asset.

The main independent engineering bottleneck remains **safe agent admission
before new CLI processes launch**, plus reviewing the older separately
scheduled orphan cleanup policy. UI style work does not authorize either
process creation or termination.
