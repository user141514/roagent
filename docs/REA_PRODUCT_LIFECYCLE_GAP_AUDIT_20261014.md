# REA Product Lifecycle Gap Audit — Codex / Claude / Orca references

Date: 2026-10-14

## Purpose

Use reverse-engineering analysis (REA) as a design method. Do not copy proprietary code or assets. Extract invariants:

- ownership model
- state transitions
- recovery behavior
- user-visible feedback
- resource lifetime rules

## Observed RoAgent position

RoAgent already has a strong Runtime Core boundary:

- Runtime Core owns durable lifecycle transitions.
- Adapter/UI layers observe or request transitions.
- External effects use UNKNOWN rather than guessing after timeout.
- Orca worker cleanup uses native ownership evidence rather than PID heuristics.

## Gap 1 — Creation boundary control

Current strength:
- completed-worker cleanup is safe.

Remaining gap:
- preventing excessive worker creation before resource pressure occurs.

Required future slice:

```
request
  -> admission check
  -> resource budget
  -> owner-bound dispatch
  -> execution
  -> release
```

Do not solve this with a global process killer.

## Gap 2 — Session identity

Reference pattern extracted:

- logical identity must survive UI restart;
- process identity must be bound to an incarnation;
- stale sessions must not become active again.

RoAgent already has runtime incarnation checks. Extend the same invariant to future Chat/Work sessions.

## Gap 3 — Recovery UX

Mature desktop agents expose:

- current state;
- why waiting;
- whether user action is required;
- whether retry is safe.

RoAgent should continue moving toward evidence-first UI:

```
state
 -> evidence
 -> allowed action
 -> blocked action reason
```

## Gap 4 — Provider abstraction

Codex, Claude-like agents and Orca should remain adapters.

Invariant:

```
Provider event != Runtime truth

Provider observation -> Runtime evidence -> state transition
```

## 2026-10-16 REA scope correction and visual implementation

Static REA was rerun on the bounded local Claude and Codex Desktop
JavaScript samples. It found, respectively, 11/5 window candidates and 8/17
dynamic IPC operations. It did **not** resolve channel pairs or establish
runtime animation, exact code paths, or IPC authorization. Do not attribute a
visual brush algorithm or security guarantees to those static results.

The actual visual revision is original, source-reviewable RoAgent work:
three tapered pressure ribbons, delicate secondary ink strokes and a
calligraphic Chinese display font, backed by real Electron light/dark
screenshots and interaction tests. See `docs/REA_CALLIGRAPHY_UI_AUDIT_20261016.md`.
This does not change the authoritative worker-admission gap below.

## Next implementation priority

1. Add admission control for new worker dispatches.
2. Connect recovered workflow assets after authorized import.
3. Extend lifecycle observability without creating another source of truth.
4. Continue REA comparison only for design invariants, not UI cloning.
