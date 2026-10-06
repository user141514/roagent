# Runtime V1.2 Goal Specification

Status: post-V1.1 product-model slice
Base: accepted V1.1 recovery slice at Checkpoint F

## Objective

Make `Goal` a first-class persisted/operator object so a user can express
what should happen and its acceptance criteria, and Tasks can explicitly belong
to that intent.

This slice does **not** add a planner, scheduler, workflow state machine, or
automatic Goal completion.

## Product model

A Goal contains:

- stable `goal_id`,
- non-empty human-readable `title`,
- non-empty `acceptance_criteria`,
- `created_at`.

A Task may contain one nullable `goal_id`.

Existing Tasks created before V1.2 migrate with `goal_id = NULL`.

## Ownership

Runtime Core is the only writer for durable Goal identity and Task→Goal
binding.

CLI, FastAPI, generated clients and UI may request or observe these values but
must not own a parallel Goal state.

Goal is a product-layer intent object, not another execution lifecycle owner.

## Invariants

1. `goal_id` is stable and unique.
2. Goal title and acceptance criteria are trimmed and non-empty.
3. A Task may reference at most one Goal.
4. Creating a Task with a non-existent Goal is rejected transactionally.
5. Goal creation and Task creation remain command-id replay safe.
6. Goal state does not infer or mutate Agent, Task, Resource, Lease, Topic or
   execution state.
7. Task success/failure/cancellation does not automatically complete or mutate
   a Goal.
8. No Goal completion state is introduced in this slice.
9. Existing V1.1 databases upgrade atomically from schema version 1 to schema
   version 2 without losing existing rows or changing existing Task lifecycle
   state.
10. New databases are created directly at schema version 2.
11. FastAPI/UI/CLI never write SQLite directly.

## Schema V2

Add table:

```text
goals(
  goal_id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  acceptance_criteria TEXT NOT NULL,
  created_at TEXT NOT NULL
)
```

Add nullable `tasks.goal_id REFERENCES goals(goal_id)`.

Add an index supporting Goal→Task projection.

### Migration 1 → 2

The migration is one SQLite transaction:

1. create `goals`,
2. add nullable `tasks.goal_id`,
3. create Goal→Task index,
4. set `PRAGMA user_version = 2`.

Failure rolls back the entire migration.

Existing Task rows remain unchanged except that the new column is NULL.

## Runtime Core commands and projections

### `create_goal`

Input:

- `command_id`
- `title`
- `acceptance_criteria`

Output receipt includes `goal_id`.

Event: `goal.created`.

### `get_goal`

Read-only projection by stable id.

### `list_goals`

Read-only creation-order projection.

### Task creation binding

`create_task` gains optional `goal_id`.

When non-null, Runtime Core proves the Goal exists in the same command
transaction before inserting the Task.

### `list_goal_tasks`

Read-only Task projection for one Goal. It validates that the Goal exists and
does not infer Goal completion from Task states.

## Operator surfaces

### CLI

- `roagent goal create`
- `roagent goal show`
- `roagent goal list`
- `roagent goal tasks`
- `roagent task create --goal-id <goal_id>`

### FastAPI

- `POST /goals`
- `GET /goals`
- `GET /goals/{goal_id}`
- `GET /goals/{goal_id}/tasks`
- existing `POST /tasks` accepts optional `goal_id`

### Runtime Inspector

Add a compact Goal panel that can create/inspect Goals and show their Tasks.
It uses only the generated Runtime API and keeps no authoritative Goal state.

## Acceptance

1. Empty title/acceptance criteria are rejected.
2. Goal command replay produces one Goal/event.
3. Goal persists across Runtime Core restart.
4. Task creation may bind an existing Goal.
5. Missing Goal binding is rejected with no Task/event side effect.
6. Existing unbound Task behavior remains unchanged.
7. Goal→Task projection reconstructs after restart.
8. V1 schema with existing Task data migrates to V2 and preserves data.
9. Migration failure is transactional.
10. CLI/FastAPI/OpenAPI/generated TypeScript client expose the bounded surface.
11. Browser Goal flow works against a real local Runtime daemon.
12. Full Python tests, ruff, strict TypeScript typecheck, Vite build and
    `git diff --check` pass.
13. Independent OMP audit returns PASS / ON_PLAN before Checkpoint G is
    accepted.

## Explicitly deferred

- Goal lifecycle/status,
- automatic Goal completion,
- planner/decomposition,
- task dependency DAGs,
- allocation/scheduling,
- Goal edits/version history,
- Artifact ownership,
- remote/distributed Goal coordination.
