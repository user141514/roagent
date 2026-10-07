# Mission Control Operability Hardening — Phase 18

Status: implementation slice

## Problem

Two operator-facing defects remain after the Windows launcher slice:

1. Mission Control blocks Task provisioning when Agents exist but none are
   `ACTIVE`, while offering no supported recovery action.
2. Running RoAgent creates SQLite WAL/SHM files under `.roagent/`, leaving the
   source worktree visibly dirty even though those files are local Runtime state.

Neither defect requires a new Runtime lifecycle, a second authority, or native
packaging.

## Authority boundary

Runtime Core remains the sole acceptance authority for Agent lifecycle and Task
provisioning.

Mission Control may only request existing transitions:

- `CREATED -> CONFIGURED`
- `CONFIGURED -> ACTIVE`

Mission Control must never mutate Agent state locally or infer success from UI
state. After every recovery attempt, including partial failure, it rereads the
Agent inventory.

If all existing Agents are `FINALIZED`, the operator may explicitly bootstrap
one new local Agent through the existing create/configure/activate APIs. This is
a recovery action, not a general Agent administration surface.

## Recovery policy

When provisioning a Task:

- zero Agents: preserve existing atomic Runtime bootstrap behavior;
- at least one ACTIVE Agent: no recovery UI;
- no ACTIVE Agents and one recoverable Agent: offer one explicit restore action;
- no ACTIVE Agents and multiple recoverable Agents: require explicit operator
  selection;
- no ACTIVE Agents and all existing Agents FINALIZED: offer explicit local-Agent
  bootstrap.

Recoverable states are only `CREATED` and `CONFIGURED`.

## Local Runtime state hygiene

`.roagent/` is local Runtime state and must not be tracked by Git. The
repository ignores the directory so SQLite database, WAL, SHM and future local
Runtime sidecars do not create false source-code dirtiness.

This ignore rule does not make `.roagent/` product authority; Runtime Core still
owns the database contents while running.

## Acceptance

- pure recovery-policy tests cover first-use, active, created, configured,
  multiple-candidate, and finalized-only cases;
- Mission Control typecheck and production build pass;
- a real disposable Runtime with exactly one CREATED Agent shows the recovery
  control;
- clicking the UI produces authoritative `agent.configured` then
  `agent.activated` events;
- the recovery card disappears after the Agent becomes ACTIVE;
- `.roagent/runtime.sqlite3-wal` and `.roagent/runtime.sqlite3-shm` are ignored;
- full Python/frontend gates remain green;
- independent read-only OMP Checkpoint O reports PASS / ON_PLAN.

## Explicitly deferred

- general Agent CRUD/admin workspace;
- changing Agent lifecycle semantics;
- silent auto-activation during Task provisioning;
- Electron/Tauri/native folder selection;
- distributed Agent control.
