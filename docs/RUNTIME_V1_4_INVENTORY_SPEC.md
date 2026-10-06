# Runtime V1.4 Operator Inventory Specification

Status: post-V1.3 usability slice  
Base: accepted V1.3 Artifact slice at Checkpoint H

## Objective

Remove opaque-id memorization from normal Mission Control navigation by exposing
read-only inventories for existing Runtime Core objects.

This slice adds projections only. It does not add a planner, scheduler, Agent
allocation policy, new lifecycle transition, or frontend-owned state authority.

## User outcome

A user can browse existing Goals, Tasks, Artifacts and Channels in Mission
Control and select one by human-readable metadata instead of manually typing
`task_...`, `artifact_...` or `topic_...`.

Agent inventory is available as a read-only relation/projection for Task and
Channel context. Agent lifecycle remains Runtime Core-owned and is not promoted
to the beginner default workflow.

## Model

Runtime Core already owns stable identities and current state for:

- ManagedAgent,
- Goal,
- ActionTask,
- Artifact,
- Topic.

V1.4 adds only creation-order inventory projections:

- `list_agents`
- `list_tasks`
- existing `list_goals`
- `list_artifacts`
- `list_topics`

Each projection is derived directly from authoritative current-state tables.
No inventory cache is persisted separately.

## Invariants

1. Inventory methods are read-only.
2. Inventory reads create no command, receipt or event.
3. Inventory order is deterministic: `created_at`, then stable id.
4. Returned objects use the same projection types as single-object `get_*`.
5. Inventory state never changes lifecycle, ownership, delivery or evidence.
6. FastAPI/CLI/UI never write a second inventory registry.
7. Frontend may cache inventory only as disposable presentation state.
8. Selecting an inventory row never implies a lifecycle transition.
9. Agent inventory is informational; V1.4 does not add automatic allocation or
   beginner-facing Agent lifecycle controls.
10. Existing exact-id lookup remains available as diagnostic fallback.

## Runtime Core projections

### `list_agents()`

Returns all ManagedAgents ordered by creation time and id.

### `list_tasks()`

Returns all ActionTasks ordered by creation time and id.

### `list_artifacts()`

Returns all Artifact references ordered by creation time and id.

### `list_topics()`

Returns all Topics ordered by creation time and id.

## Operator surfaces

FastAPI:

- `GET /agents`
- `GET /agents/{agent_id}`
- `GET /tasks`
- existing `GET /tasks/{task_id}`
- existing `GET /goals`
- `GET /artifacts`
- existing `GET /artifacts/{artifact_id}`
- `GET /topics`
- existing `GET /topics/{topic_id}`

CLI:

- `agent list`, `agent show`
- `task list`
- `artifact list`
- `topic list`

Mission Control:

- Goals, Tasks, Artifacts and Channels show inventory rows/cards first;
- selecting a row loads the existing authoritative detail route;
- exact-id lookup remains secondary/advanced;
- Agent inventory may appear only as relation/diagnostic context in this slice.

## Acceptance

1. Runtime inventory methods are restart-safe and deterministic.
2. Inventory reads emit no events or receipts.
3. CLI/FastAPI list projections match Runtime Core objects.
4. OpenAPI snapshot and generated TypeScript client remain fresh.
5. Mission Control normal browse flow no longer requires typing opaque ids for
   Goal, Task, Artifact or Channel selection.
6. Frontend stores inventory arrays only as disposable read projections.
7. Existing mutation and lifecycle paths are unchanged.
8. Full Python tests, ruff, strict TypeScript typecheck, Vite build and
   `git diff --check` pass.
9. Independent OMP audit returns PASS / ON_PLAN before Checkpoint I.

## Deferred

- automatic Agent allocation,
- Task planner/decomposition,
- pagination/filter/search protocol,
- remote inventory,
- virtualized large lists,
- server push/inventory invalidation,
- Agent lifecycle redesign,
- user-facing workflow canvas.
