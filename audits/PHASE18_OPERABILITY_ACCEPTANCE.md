# Phase 18 Mission Control Operability Acceptance

Status: implementation complete, pending Checkpoint O acceptance

Date: 2026-10-07  
Branch: `feat/mission-control-bilingual-v2`  
Authority: `docs/MISSION_CONTROL_OPERABILITY_V1_SPEC.md`

## Problem reproduced

Task provisioning intentionally rejects an existing Agent inventory with no
ACTIVE Agent. Runtime Core does not silently activate one.

Before Phase 18, Mission Control mirrored that block but offered no supported
operator action, creating a product dead end.

## Policy implementation

`frontend/src/agent-recovery.ts` is a pure decision layer. It never mutates
Runtime state.

Policy:

- zero Agents -> no recovery UI; existing Runtime provisioning bootstrap remains
  authoritative;
- any ACTIVE Agent -> no recovery UI;
- CREATED -> configure then activate;
- CONFIGURED -> activate only;
- multiple CREATED/CONFIGURED candidates -> explicit operator selection;
- finalized-only inventory -> explicit local-Agent bootstrap.

Mission Control calls only the existing Runtime API transitions. A `finally`
path rereads Agent inventory after every recovery attempt, including partial
failure.

## Policy tests

`npm --prefix frontend test`:

- first-use / already-active -> no recovery,
- CREATED -> configure + activate,
- CONFIGURED -> activate,
- multiple candidates -> explicit candidate set,
- finalized-only -> explicit bootstrap.

Result: **5 passed**.

## Real browser acceptance

A disposable schema-v3 Runtime was created at:

`C:\Users\Administrator\AppData\Local\Temp\roagent-phase18-agent-recovery.sqlite3`

Initial state:

- Agent `agent_b2ff7f3205034b84853fa5fbb412ce33`
- name: `Recovery QA Agent`
- state: `created`
- Goal: `Agent recovery QA`

The production-built Mission Control was served on
`http://127.0.0.1:8012/` and opened in a real Edge tab through the existing OMP
Browser Relay/CDP path.

Observed Tasks workspace before recovery:

- bilingual recovery card visible,
- candidate displayed as `Recovery QA Agent · created`,
- `恢复 Agent / Restore Agent` enabled,
- Task provisioning remained blocked until Agent recovery.

The recovery button was clicked in the browser. No direct API command was used
as the operator action.

Authoritative Runtime read-back after the click:

- Agent state -> `active`
- event sequence:
  1. `agent.created`
  2. `agent.configured`
  3. `agent.activated`

The UI then reread inventory, removed the recovery card, and displayed
`Recovery QA Agent · 活动 / ACTIVE` plus the completion message.

## Local Runtime state hygiene

No tracked repository file exists under `.roagent/`.

The repository now ignores `/.roagent/`. Verified with `git check-ignore`
for:

- `.roagent/runtime.sqlite3`
- `.roagent/runtime.sqlite3-wal`
- `.roagent/runtime.sqlite3-shm`

All resolve to the explicit `/.roagent/` rule.

## Full gates

- `npm --prefix frontend test` — 5 passed
- `npm --prefix frontend run typecheck` — PASS
- `npm --prefix frontend run build` — PASS
- `uv run pytest -q` — **190 passed**
- `uv run ruff check .` — PASS
- `git diff --check` — PASS

Only the existing Starlette/httpx deprecation warning remains.

## Scope

No Runtime Core schema/state transition changed.
No new API route was added.
No Agent administration workspace was added.
No Electron/Tauri/native packaging entered the slice.
