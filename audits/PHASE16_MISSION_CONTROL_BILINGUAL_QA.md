# Phase 16 — Mission Control bilingual visual QA

Date: 2026-10-07
Host: pc2
Branch: `feat/mission-control-bilingual-v2`
Phase base: `6e578f5 docs(ui): define bilingual Mission Control unification`

## Scope

This audit covers the presentation-only Phase 16 slice:

- bilingual copy coverage,
- art-directed workspace composition,
- real-browser desktop and narrow-layout behavior,
- preservation of Runtime Core authority,
- runnable Task provisioning reachability.

It does not change Runtime Core lifecycle, evidence, resource ownership, FastAPI
contracts, or Electron scope.

## Static gates

After the Phase 16 frontend changes:

- `npm --prefix frontend run typecheck`: PASS
- `npm --prefix frontend run build`: PASS
- `git diff --check -- frontend`: PASS

The first browser pass found one load-only console issue:
`/favicon.ico -> 404`. The presentation shell was then corrected by declaring a
data favicon and replacing the stale `RoAgent Inspector` browser title with
`RoAgent 任务控制台 · Mission Control`. The static gates were rerun and passed.

## Disposable Runtime fixture

A disposable schema-v3 Runtime was created through normal Runtime Core CLI
commands, not by editing SQLite directly.

Database:

`C:\Users\Administrator\AppData\Local\Temp\roagent-phase16-qa-20261006-2140.sqlite3`

Fixture identities:

- ACTIVE Agent:
  `agent_32a1284ae44d4528905cbcdd0f600c79`
- Goal:
  `goal_ed78d1f481e045478e6b4b0eb05b97c0`
- Seed PENDING Task:
  `task_b5b01e0ffd3e49369f7dceafa05cbf38`
- Artifact:
  `artifact_7842ddc1685b4c02baa69c9748ffcf6e`
- Channel:
  `topic_8a3752c51d3a4ba6b592af8cb90db2e8`

Runtime health was independently reread as:

`{"ready":true,"schema_version":3}`

Vite was served on `127.0.0.1:5173` and proxied to the Runtime on
`127.0.0.1:8000`.

## Real-browser evidence

Browser: local Microsoft Edge 154 driven through the installed
`puppeteer-core` package in a disposable headless browser instance.

Viewports:

- desktop: 1440 × 1000
- narrow: 390 × 844

| Workspace | Desktop overflow | Desktop Inspector | Narrow overflow | Narrow Inspector | Vite overlay | Browser/runtime issues |
| --- | ---: | --- | ---: | --- | --- | ---: |
| Overview | 0 px | visible | 0 px | hidden | absent | 0 |
| Goals | 0 px | visible | 0 px | hidden | absent | 0 |
| Tasks | 0 px | visible | 0 px | hidden | absent | 0 |
| Artifacts | 0 px | visible | 0 px | hidden | absent | 0 |
| Channels | 0 px | visible | 0 px | hidden | absent | 0 |
| Events | 0 px | visible | 0 px | hidden | absent | 0 |

Additional browser observations:

- every visible `.bilingual-label` preserved Chinese-first / English-second DOM
  ordering,
- Overview hero heading rendered as
  `操作工作，而不是操作机器。 / Operate the work, not the machinery.`,
- Overview system-art overlap with hero copy: **0 px²**,
- Overview system-art overlap with workspace cards: **0 px²**,
- browser title:
  `RoAgent 任务控制台 · Mission Control`,
- console errors/warnings after the favicon correction: **0**,
- failed / HTTP >=400 application requests: **0**,
- right Inspector was visible at desktop width and hidden at 390 px according to
  the existing responsive rule,
- core create/browse/run/abandon/register/subscribe/publish/load controls remained
  reachable,
- Channels pending-delivery controls were reachable; one pending delivery was
  loaded and `Acknowledge` was visible but was **not** clicked.

## Task provisioning smoke

The real browser provisioned:

- title: `Browser provisioning smoke`
- Task:
  `task_031ee9d22fa643af9c58d45f87fc82ef`
- state: `pending`
- Goal:
  `goal_ed78d1f481e045478e6b4b0eb05b97c0`
- Agent:
  `agent_32a1284ae44d4528905cbcdd0f600c79`

Because exactly one ACTIVE Agent existed, the normal Task flow did not require an
Agent chooser.

The authoritative worktree binding was then reread from Runtime Core:

- Resource:
  `resource_182c3227b1ac4b699b5992f3bd08f4b8`
- Claim:
  `claim_dbff36140684458089a1613152ce0a41`
- generation: `1`
- locator:
  `C:\Users\Administrator\AppData\Local\Temp\roagent-phase16-provision-smoke`

The browser did not Run, Abandon, Cancel, or Recover this Task.

## Result

Task 16.1 bilingual coverage: **PASS**
Task 16.2 visual unification: **PASS**
Task 16.3 whole-Mission-Control browser QA: **PASS**

The Phase 16 presentation slice is ready for the full pre-commit gates and
Checkpoint M. This document does not accept Checkpoint M; that remains an
independent OMP decision.
