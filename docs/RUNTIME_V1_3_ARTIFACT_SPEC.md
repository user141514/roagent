# Runtime V1.3 Artifact Specification

Status: post-V1.2 product-model slice  
Base: accepted V1.2 Goal slice at Checkpoint G

## Objective

Make `Artifact` a first-class persisted/operator object so a user can answer:

> What durable output reference did this Task produce or register?

This slice adds durable Artifact **references** only. It does not make the runtime
a file store, content-addressed blob store, package registry, provenance engine,
or workflow system.

## Product model

An Artifact contains:

- stable `artifact_id`,
- one owning/source `task_id`,
- non-empty human-readable `name`,
- non-empty `kind`,
- non-empty `locator`,
- `created_at`.

Examples:

- name: `report.md`, kind: `file`, locator: `E:/worktree/report.md`
- name: `experiment output`, kind: `directory`, locator: `E:/runs/exp-42`
- name: `published report`, kind: `url`, locator: `https://...`

`kind` and `locator` are intentionally generic strings in this slice. The
runtime stores the reference; it does not interpret provider-specific or
filesystem-specific semantics.

A Task may have zero or many Artifacts.

## Composition decision

Artifact overlaps conceptually with existing Task result, observations and
resources, so their responsibilities must stay separate.

### Task result

`Task.result` is the normalized execution result summary accepted through the
existing trusted completion evidence path.

Artifact is not a replacement for `Task.result`, and Task result does not need
to enumerate every Artifact.

### Observation / evidence

Artifact registration is **not proof that the referenced output exists or is
correct**.

A locator can become stale after registration. File existence, checksums,
content validation or publication success require separate observations if a
future feature needs those guarantees.

Artifact rows are never admissible terminal Task evidence.

### Resource / ResourceClaim

Artifact does not own, lock or reserve the referenced path or URL.

ResourceClaims remain the authority for exclusive execution resources such as
worktrees.

### Goal

Artifact stores no `goal_id`.

Goal→Artifact is derived through:

```text
Goal -> Task -> Artifact
```

This avoids a second independently mutable Goal/Artifact relationship.

## Ownership

Runtime Core is the only writer for durable Artifact identity and Task→Artifact
association.

CLI, FastAPI, generated clients and UI may request or observe Artifact state but
must not write SQLite directly or maintain a parallel authoritative Artifact
registry.

## Invariants

1. `artifact_id` is stable and unique.
2. `task_id`, `name`, `kind` and `locator` are accepted only through
   Runtime Core.
3. `name`, `kind` and `locator` are trimmed and non-empty.
4. Artifact creation for a non-existent Task is rejected transactionally.
5. Artifact creation is command-id replay safe.
6. One Task may have many Artifact rows.
7. Artifact creation does not mutate Task state, Task result, Goal state,
   ResourceClaims, leases, Topics or Agent lifecycle.
8. Artifact presence never starts, succeeds, fails, cancels or completes a Task
   or Goal.
9. Artifact rows are not terminal evidence and cannot bypass the existing
   observation/evidence gate.
10. Artifact registration does not prove locator existence, durability or
    content correctness.
11. Existing V1.2 databases upgrade atomically from schema version 2 to schema
    version 3 without changing existing rows or lifecycle state.
12. New databases bootstrap directly at schema version 3.
13. FastAPI/UI/CLI never write SQLite directly.

## Schema V3

Add table:

```text
artifacts(
  artifact_id TEXT PRIMARY KEY,
  task_id TEXT NOT NULL REFERENCES tasks(task_id),
  name TEXT NOT NULL,
  kind TEXT NOT NULL,
  locator TEXT NOT NULL,
  created_at TEXT NOT NULL
)
```

Add an index supporting Task→Artifact projection.

### Migration 2 -> 3

The migration is one SQLite transaction:

1. create `artifacts`,
2. create Task→Artifact index,
3. set `PRAGMA user_version = 3`.

Failure rolls back the entire migration.

No existing Goal, Agent, Task, Topic, Resource, Lease, observation, event or
command row changes.

## Runtime Core commands and projections

### `create_artifact`

Input:

- `command_id`
- `task_id`
- `name`
- `kind`
- `locator`

The Task must exist in the same command transaction.

Output receipt includes `artifact_id`.

Event: `artifact.created`.

Creating an Artifact is legal for any existing Task state because the Artifact
is only a durable reference and does not imply execution completion.

### `get_artifact`

Read-only projection by stable id.

### `list_task_artifacts`

Read-only creation-order projection for one Task. It validates that the Task
exists.

## Operator surfaces

### CLI

- `roagent artifact create`
- `roagent artifact show`
- `roagent artifact task`

### FastAPI

- `POST /artifacts`
- `GET /artifacts/{artifact_id}`
- `GET /tasks/{task_id}/artifacts`

### Runtime Inspector

Add a compact Artifact panel that can:

- register an Artifact reference for a Task,
- inspect an Artifact by id,
- list Artifacts for a Task.

The browser keeps no authoritative Artifact registry.

## Acceptance

1. Empty Artifact name/kind/locator is rejected.
2. Artifact command replay produces one Artifact/event.
3. Missing Task creation is rejected with no Artifact/event side effect.
4. Artifact persists across Runtime Core restart.
5. Task→Artifact projection reconstructs after restart.
6. One Task can own multiple Artifact references.
7. Artifact creation on a pending Task leaves that Task pending.
8. Artifact creation on a terminal Task leaves its terminal state/result intact.
9. Artifact rows cannot satisfy Task terminal evidence gates.
10. V2 schema with existing Goal/Task data migrates to V3 and preserves data.
11. Migration failure is transactional.
12. CLI/FastAPI/OpenAPI/generated TypeScript client expose only the bounded
    Artifact reference surface.
13. Browser Artifact flow works against a real local Runtime daemon.
14. Full Python tests, ruff, strict TypeScript typecheck, Vite build and
    `git diff --check` pass.
15. Independent OMP audit returns PASS / ON_PLAN before Checkpoint H is
    accepted.

## Explicitly deferred

- Artifact update/delete/version history,
- content upload/download/blob storage,
- checksum/content-addressed storage,
- automatic filesystem discovery,
- automatic extraction from provider result text,
- Artifact existence verification,
- provenance/attestation policy,
- Goal→Artifact denormalized links,
- remote/distributed Artifact storage.
