# Runtime V1.7 Runnable Task Provisioning Specification

Status: post-V1.6 product-execution slice
Base: accepted V1.6 canonical worktree ownership at Checkpoint K

## Objective

Close the first beginner-facing start flow:

> user provides a Goal, a unit of work, and a local repository/workspace;
> RoAgent creates one durable, runnable Task without requiring the user to
> manually create an Agent, create a Resource, or claim the worktree.

This slice does not add planning, decomposition, bidding, automatic retries,
workflow DAGs, or Electron-native folder selection.

## Product claim

The beginner path is:

```text
Goal
  + Task title / instruction
  + absolute local worktree path
        ↓
Runtime Core provision_task
        ↓
one ACTIVE Agent
one PENDING Task
one canonical worktree Resource
one active ResourceClaim
        ↓
existing Supervisor.run_task
```

Provisioning prepares a runnable Task. It does not automatically start external
execution.

## Why provisioning is one Runtime Core command

The existing low-level commands are individually correct:

- create Task;
- create Resource;
- claim Resource.

But composing them in the UI or FastAPI can leave valid yet partial durable
state:

- Task created, Resource creation fails;
- Task + Resource created, claim conflicts;
- retry creates additional Task/Resource identities.

Therefore the beginner product flow requires one authoritative transaction and
one replay identity.

CLI/API low-level primitives remain available for diagnostics and advanced use.

## Inputs

`provision_task` accepts:

- `command_id`;
- `goal_id`;
- `title`;
- `worktree_locator`;
- optional `agent_id` for advanced deterministic selection.

Requirements:

- title is trimmed and non-empty;
- Goal exists;
- worktree locator is a valid absolute local worktree ownership locator under
  V1.6 semantics;
- the final filesystem path does not have to exist at provisioning time;
  adapter preflight remains the execution-time existence check.

## Agent selection

V1 has no Agent capability/load/cost model. It must not invent a hidden
scheduler.

### Explicit Agent

If `agent_id` is supplied:

- Agent must exist;
- Agent must be ACTIVE;
- Runtime uses exactly that Agent.

### No explicit Agent

Runtime examines durable ManagedAgent state.

#### Exactly one ACTIVE Agent

Use it.

#### No Agents exist

Bootstrap one runtime-managed default local Agent inside the same provisioning
transaction.

The default Agent:

- receives a human-readable stable name `Local Agent`;
- is created, configured and activated in the same transaction;
- emits the ordinary lifecycle events:
  - `agent.created`
  - `agent.configured`
  - `agent.activated`

No provider/model/tool configuration is invented because the current
ManagedAgent CONFIGURED state contains no such durable fields; the daemon owns
one process-local AgentAdapter.

#### Agents exist but none are ACTIVE

Reject. Runtime must not silently activate a user-created/finalized Agent.

#### More than one ACTIVE Agent

Reject as ambiguous unless advanced `agent_id` is supplied.

True capability/load/cost selection remains V2.

## Agent-selection error

Add Runtime Core error:

`AgentSelectionRequiredError`

Use it when:

- no explicit Agent is supplied and existing Agent state is ambiguous or has no
  usable ACTIVE Agent;
- more than one ACTIVE Agent exists.

This is a product-level deterministic-selection failure, not a lifecycle
transition.

## Worktree Resource resolution

Provisioning must not create additional Resource rows merely because the same
physical path was typed with another alias.

Inside the provisioning transaction:

1. compute the V1.6 canonical worktree ownership identity;
2. reject relative/identity-unknown requested paths;
3. scan existing `kind="worktree"` Resource rows in deterministic
   `created_at, resource_id` order;
4. for absolute existing rows whose canonical identity matches:
   - choose the earliest Resource as the durable Resource identity;
5. ignore unclaimed legacy relative Resource rows for identity resolution;
6. if no matching Resource exists:
   - create one Resource row using the normalized absolute locator supplied to
     provisioning;
   - emit `resource.created`;
7. apply the same active-claim ownership gate used by ordinary
   `claim_resource`.

If an active legacy relative worktree claim exists, provisioning is rejected
conservatively under the same V1.6 identity-unknown rule.

## Atomic Task + ResourceClaim creation

After all preconditions are known to be admissible, one Runtime Core write
transaction:

1. chooses/bootstraps the Agent;
2. creates the PENDING Task bound to the Goal;
3. resolves or creates the worktree Resource;
4. acquires its exclusive ResourceClaim;
5. records ordinary events;
6. writes one command receipt.

If any step fails, none of the new Agent/Task/Resource/Claim state or events
from this provisioning command remain.

Receipt result includes:

- `task_id`;
- `goal_id`;
- `agent_id`;
- `resource_id`;
- `claim_id`;
- `state = pending`;
- `worktree_locator`;
- `default_agent_created` boolean.

Stable command replay returns the original receipt and creates no duplicate
objects/events.

## Pending Task abandonment

Provisioned Tasks claim a worktree before execution. A user must be able to
discard the pending work without permanently holding the Resource.

Add:

`abandon_pending_task`

Allowed only from `TaskState.PENDING`.

Because PENDING proves no Task execution incarnation was accepted:

- no adapter cancellation is required;
- no terminal evidence observation is required;
- Runtime Core may authoritatively transition directly:
  `PENDING -> CANCELLED`.

In one transaction:

1. verify Task is PENDING;
2. transition to CANCELLED;
3. release all active ResourceClaims owned by the Task;
4. record `task.cancelled` with reason `abandoned_before_execution`;
5. return the terminal Task state.

No liveliness lease should exist for PENDING; if an invariant-breaking active
lease exists, Runtime Core must not silently normalize it.

Replay is idempotent by stable command id.

Existing two-phase RUNNING cancellation semantics remain unchanged.

## Invariants

1. Runtime Core remains the only provisioning and Task lifecycle authority.
2. UI/FastAPI never implement Task + Resource + Claim compensation logic.
3. Provisioning is one durable command/receipt transaction.
4. Provisioning never starts external execution.
5. Goal must exist.
6. Selected Agent must be ACTIVE.
7. No hidden multi-Agent scheduling policy exists.
8. First-use default Agent creation happens only when there are zero Agents.
9. Existing non-active Agents are never silently activated.
10. Multiple ACTIVE Agents require explicit advanced selection.
11. Worktree ownership uses V1.6 canonical identity.
12. One physical worktree still has at most one active owner.
13. Command replay cannot duplicate Task/Agent/Resource/Claim objects.
14. Failed provisioning leaves no partial objects/events from that command.
15. Pending abandonment cannot call the AgentAdapter.
16. PENDING -> CANCELLED abandonment releases active claims atomically.
17. Existing RUNNING/CANCELLING cancellation semantics are unchanged.
18. Adapter UNKNOWN/reconciliation semantics remain unchanged.

## Runtime Core surface

### `provision_task`

Inputs:

```text
command_id
goal_id
title
worktree_locator
agent_id? = None
```

Returns CommandReceipt.

### `abandon_pending_task`

Inputs:

```text
command_id
task_id
```

Returns CommandReceipt.

## Operator surfaces

### FastAPI

- `POST /tasks/provision`
- `POST /tasks/{task_id}/abandon`

These are thin Runtime Core adapters.

Existing `POST /tasks/{task_id}/run` remains Supervisor-owned.

### CLI

- `roagent task provision`
- `roagent task abandon`

Advanced optional `--agent-id` is available but not required in the normal
one-active-Agent case.

### Mission Control

Beginner Task creation asks for:

- Goal;
- Task title/instruction;
- local workspace path.

It does **not** show Agent selection in the default form.

If backend reports Agent-selection ambiguity, an Advanced section may expose
the ACTIVE Agent inventory for explicit selection.

A provisioned PENDING Task shows:

- selected Goal;
- assigned Agent as read-only context;
- worktree binding;
- Run;
- Abandon.

The browser never creates Resource/Claim state itself.

Browser path input remains text-based in this slice. Electron/native folder
picker is deferred.

## Bilingual / visual requirement

The Mission Control implementation of this slice must also consume the separate
design requirement preserved on `feat/bilingual-visual-v1`:

- core beginner-facing labels/actions are bilingual-ready;
- default product surface uses Chinese primary + concise English secondary
  labeling;
- Task provisioning and Task detail receive the modern art-directed Mission
  Control treatment defined in `frontend/DESIGN.md`;
- language and visual preferences remain local presentation state only.

Do not turn this slice into a full UI redesign; apply the design system to the
new Task flow and shared navigation primitives only.

## Acceptance

### Atomic provisioning

1. first-use database with Goal and zero Agents provisions:
   - one ACTIVE default Agent;
   - one PENDING Task;
   - one worktree Resource;
   - one active claim.
2. command replay creates no duplicates.
3. exactly one existing ACTIVE Agent is selected automatically.
4. explicit ACTIVE Agent is honored.
5. explicit non-ACTIVE Agent is rejected without side effects.
6. existing Agents but zero ACTIVE Agents reject without creating default Agent.
7. multiple ACTIVE Agents reject unless explicit selection is supplied.
8. missing Goal rejects without side effects.
9. worktree alias resolves to the existing canonical Resource rather than
   creating a duplicate.
10. active canonical worktree conflict rolls back all provisioning objects.
11. legacy active relative claim blocks provisioning conservatively.
12. restart reconstructs the same provisioned state.

### Abandonment

13. PENDING provisioned Task can become CANCELLED without adapter evidence.
14. abandonment releases the worktree claim.
15. abandonment replay is idempotent.
16. RUNNING Task cannot use the abandonment path.
17. abandoned Task cannot subsequently run.

### Operator/UI

18. CLI/FastAPI/generated client expose only thin provisioning/abandon adapters.
19. Mission Control can provision from Goal + title + workspace without
    manually creating Agent/Resource/Claim.
20. normal one-active-Agent path shows no Agent chooser.
21. ambiguity exposes Agent selection only under Advanced.
22. real browser smoke proves provision -> browse -> abandon and
    provision -> run (with FakeAgentAdapter in test API) while preserving
    authority boundaries.
23. core Task-flow labels/actions satisfy the bilingual-ready design baseline.
24. full Python tests, Ruff, TypeScript typecheck, Vite build and diff check pass.
25. independent OMP audit returns PASS / ON_PLAN before Checkpoint L.

## Explicitly deferred

- task decomposition/planning;
- capability/load/cost Agent bidding;
- provider/model/tool-specific ManagedAgent configuration;
- automatic Agent reassignment;
- automatic Task execution immediately after provisioning;
- Electron/native folder picker;
- remote workspace identity;
- Resource garbage collection;
- deleting abandoned Task rows.
