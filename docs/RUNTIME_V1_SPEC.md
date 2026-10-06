# Runtime V1 Specification

Status: authoritative Step 5 contract
Product root: `E:\\roagent`

## Objective

Build a local-first Agent Runtime whose control semantics are closer to robotics middleware than to chat orchestration. A developer should be able to run and supervise software agents without learning internal process machinery, while lifecycle, ownership, side effects, evidence, and recovery remain explicit.

Beginner-facing product objects remain: Goal, Agent, Task, Channel, Artifact. V1 makes Agent, Task and Channel first-class runtime/operator entities. Goal and Artifact are intentionally deferred as first-class persisted/operator objects until their ownership and lifecycle semantics are specified; they are product-layer concepts, not additional V1 kernel primitives.

## System outcome

A developer can start a local agent task, observe authoritative progress, cancel it while the provider execution is still authoritatively identified, and restart the runtime without losing or contradicting durable control state. Ambiguous external effects remain explicit as UNKNOWN and are never blindly retried. A dedicated operator reconciliation/recovery surface for UNKNOWN `running`/`cancelling` tasks is deferred beyond V1 rather than being inferred from missing process state.

## Composition gate

Potential actors are Runtime Core, Agent Adapter, Supervisor, persistence, FastAPI, frontend, watchdog, and external subprocesses.

Illegal combined state to exclude: an agent reports `done`, the frontend marks a Task complete, the subprocess is still mutating the worktree, the watchdog retries, and a coordinator assigns the same work elsewhere.

Decision: lifecycle, command acceptance, resource ownership, and durable Task state are accepted only through Runtime Core commands and events.

## Architecture boundary

```text
UI / CLI / FastAPI
       |
       v
   Command API
       |
       v
+------------------+
|   Runtime Core   |
| domain + rules   |
+------------------+
       |
       +---- SQLite transaction + event ledger
       |
       v
 Supervisor / Executor
       |
       +---- AgentAdapter
       +---- ToolAdapter
       +---- ResourceAdapter
       |
       v
 External process/world
       |
       v
 Observations / receipts
       |
       +---- Runtime Core
```

`runtime_core` must have no dependency on FastAPI, React, terminal UI, or a specific model provider.

## Kernel primitives

V1 first-class primitives:

1. ManagedAgent
2. ActionTask
3. Topic / ChannelPolicy
4. Command + CommandReceipt
5. Lease / Liveliness
6. Resource + ResourceClaim
7. Observation / Fact
8. Event
9. Supervisor

The first vertical slice began with 1, 2, 4, 6, 7 and 8 plus a minimal Supervisor/FakeAgentAdapter. V1 now implements all listed kernel primitives, including Lease/Liveliness and local Topic/ChannelPolicy delivery, and Phase 8 closes the supported local run/cancel operator path. Remaining work is explicitly deferred post-V1 scope, not another V1 kernel primitive.

## Topic / Channel identity and policy

Task 6.1 introduces only durable Topic identity, policy metadata and declared subscriptions. Publish/delivery semantics come later in Phase 6.

A Topic has:
- stable `topic_id`,
- unique human-readable `name`,
- non-empty `payload_schema` identifier/version such as `review.verdict/v1`,
- one explicit `ChannelPolicy`,
- `created_at`.

The V1 ChannelPolicy value object contains:
- `reliability`: `reliable | best_effort`,
- `durability`: `retained | volatile`,
- `history`: `keep_last | keep_all`,
- positive integer `depth`,
- optional positive finite `ttl_seconds`,
- optional positive finite `deadline_seconds`.

Task 6.1 validates and persists those values but does not yet enforce delivery behavior; Task 6.4 owns policy enforcement.

A declared subscription binds one existing ManagedAgent to one Topic:
- stable `subscription_id`,
- `topic_id`,
- `subscriber_agent_id`,
- `created_at`,
- nullable `removed_at`.

Invariant: at most one active subscription exists for a given `(topic_id, subscriber_agent_id)`. An unsubscribed historical row remains durable and the same Agent may later create a new subscription. Subscription state is message-routing state only; it never changes Agent or Task lifecycle state.

Task 6.1 creates no message, delivery, acknowledgement or wakeup state.

## Reliable retained Topic publish

Task 6.2 introduces the first delivery effect only for Topics whose policy is both `reliable` and `retained`. Other policy combinations are rejected until Task 6.4 owns their actual semantics.

One accepted `publish_topic` command transactionally creates:
- one durable `TopicMessage` with stable `message_id`, Topic identity, JSON payload and `published_at`,
- one durable `TopicDelivery` for every active subscription observed in the same Runtime Core transaction,
- append-only events explaining the accepted publish and fan-out.

Each delivery has stable `delivery_id`, `message_id`, `subscriber_agent_id`, `created_at`, and a nullable `acknowledged_at` reserved for Task 6.3.

Invariants:
- command-id replay returns the original message/delivery receipt and creates no duplicate fan-out,
- each `(message_id, subscriber_agent_id)` has at most one delivery,
- inactive/historical subscriptions receive no new delivery,
- zero-subscriber publish still creates the retained message,
- message/delivery state never mutates Agent or Task lifecycle state,
- no in-process wakeup is authoritative; Task 6.5 may later derive wakeups from committed delivery state.

Task 6.2 does not acknowledge, consume, expire, drop or retry deliveries.

## Topic delivery acknowledgement and restart semantics

Task 6.3 adds explicit acknowledgement for durable per-subscriber deliveries.

A delivery is durably unacknowledged while `acknowledged_at IS NULL`. The Runtime Core pending-work projection additionally applies ChannelPolicy eligibility such as TTL, so an unacknowledged but expired delivery is no longer pending work. A subscriber acknowledges by stable `delivery_id` plus its own stable `subscriber_agent_id`.

Rules:
- only the subscriber bound into the delivery may acknowledge it,
- first acknowledgement sets `acknowledged_at` and appends one acknowledgement event,
- acknowledging an already-acknowledged delivery is an idempotent no-op even under a new command id and does not append a duplicate acknowledgement event,
- replaying the same command id still uses ordinary command-receipt replay,
- removing the subscription after publish does not invalidate an already-created delivery,
- restart reconstructs both pending and acknowledged delivery state from SQLite,
- acknowledgement is message-routing state only and never changes Agent or Task lifecycle state.

Task 6.3 does not implement policy expiry, retry scheduling, delivery deletion or wakeups.

## V1 ChannelPolicy enforcement

Task 6.4 gives the persisted ChannelPolicy concrete local semantics while keeping SQLite/event history as the audit substrate.

Reliability:
- `reliable`: publish creates durable per-subscriber TopicDeliveries, so pending work survives restart until acknowledgement or expiry,
- `best_effort`: publish creates no durable TopicDelivery; Task 6.5 may notify currently-live subscribers through an in-process wakeup projection.

Durability/history:
- `retained + keep_all`: the retained-history projection exposes every unexpired message,
- `retained + keep_last`: the retained-history projection exposes at most the newest `depth` unexpired messages,
- `volatile`: the retained-history projection is empty.

Physical SQLite message/event rows may remain as black-box audit evidence even when the channel is `volatile`; storage for audit is not channel retention or late-subscriber delivery authority.

TTL:
- an unexpired message is eligible for retained history and reliable pending delivery,
- after `published_at + ttl_seconds`, the message is excluded from retained history and its deliveries are excluded from pending work,
- acknowledgement after TTL expiry is rejected,
- Task 6.4 does not physically delete expired audit rows.

Deadline:
- if `deadline_seconds` is null, deadline is never missed,
- otherwise the deadline projection compares current time to the most recent publish, or Topic creation time before the first publish,
- deadline status is derived/read-only and never changes Agent or Task lifecycle state.

History/TTL/deadline projections are restart-safe because they derive only from committed Topic/message state plus current time.

## In-process Topic wakeup projection

Task 6.5 adds an optional in-process wakeup sink that runs only after a new publish command has committed.

A `TopicWakeup` contains:
- `topic_id`,
- `message_id`,
- `subscriber_agent_id`,
- optional `delivery_id` for reliable delivery.

Rules:
- wakeups are emitted only for subscribers that were active in the accepted publish transaction,
- command replay emits no duplicate wakeup,
- reliable wakeup is only a hint; SQLite TopicDelivery remains authoritative pending/ack state,
- best-effort wakeup has no durable TopicDelivery and may be lost when no live listener exists,
- listener/sink failure cannot roll back or invalidate an already-committed publish,
- a restarted process does not replay historical wakeups automatically,
- the wakeup hub stores no durable message or lifecycle state.

No Redis/NATS/Zenoh or second transport daemon is introduced.

## Stable identities

Every durable object has a stable logical id. External executions additionally use a process incarnation id. PID alone is never durable identity.

Minimum ids: `agent_id`, `task_id`, `resource_id`, `claim_id`, `lease_id`, `command_id`, `event_id`, `incarnation_id`.

## ManagedAgent lifecycle

Steady states:

```text
created -> configured -> active
               ^          |
               |----------|
created -> finalized
configured -> finalized
```

Allowed transitions:
- created -> configured
- configured -> active
- active -> configured
- configured -> finalized
- created -> finalized

Everything else is rejected. Error/loss information is recorded separately from steady lifecycle in V1.

## ActionTask lifecycle

```text
pending -> running -> succeeded
                   -> failed
running -> cancelling -> cancelled
```

Terminal states: succeeded, failed, cancelled.

A subprocess exit alone is not a Task terminal transition. A terminal transition requires a Runtime Core command/result path.

## Command semantics

Every side-effecting request has:

```text
command_id
kind
target_id
payload_hash
issued_at
```

Rules:
1. A new `command_id` may be accepted once.
2. Repeating the same id with identical kind/target/payload returns the recorded receipt/result.
3. Reusing the same id with different payload is rejected.
4. A timeout after external effect dispatch is UNKNOWN until reconciled.
5. The runtime must not blind-retry an UNKNOWN effect.

## Event ledger

Events are append-only evidence of accepted state transitions.

Minimum fields: event_id, event_type, aggregate_type, aggregate_id, command_id, causation_id, correlation_id, occurred_at, payload_json.

Current operational state tables are materialized state. V1 is not full event sourcing; the ledger exists to explain and reconstruct accepted transitions.

## Resource claims

Resource: stable resource_id, kind, locator.

V1 ResourceClaims are inherently exclusive; there is no configurable claim mode yet.

ResourceClaim fields: claim_id, resource_id, owner_task_id, generation, acquired_at, released_at.

Invariant: at most one unreleased claim exists for a resource. Acceptance is transactional at the Runtime Core/persistence boundary.

For `worktree` resources, a Task may hold at most one active worktree claim. Runtime Core rejects a second worktree claim and treats multiple active worktree claims in pre-existing state as an invariant violation rather than selecting one arbitrarily. `get_task_worktree_binding(task_id)` is the read-only projection used by Supervisor/provider adapters; adapters never query SQLite or infer cwd independently.

Initial resource kind: `worktree`.

## Liveliness leases

A liveliness lease is a durable, time-bounded claim that one adapter holder is still responsible for one Task execution incarnation.

Minimum fields: `lease_id`, `task_id`, `holder_id`, `incarnation_id`, `acquired_at`, `renewed_at`, `expires_at`, `released_at`.

Rules:
- only a `running` Task with a durable `incarnation_id` may acquire a lease,
- at most one unreleased liveliness lease exists per Task,
- renewal must match both the durable holder and the current Task incarnation,
- renewal is allowed while the Task is `running` or `cancelling`,
- an expired lease cannot be renewed or resurrected,
- terminal Task transitions release the active lease transactionally,
- lease expiry is evidence of missing liveness, not by itself a terminal Task transition.

Task 3.3 consumes this primitive to record process loss and apply failsafe policy. PID existence is never substituted for lease/incarnation identity.

## Observation model

Facts are classified as:
- `observed`: runtime/tool/file/process/API evidence,
- `reported`: an agent says something,
- `inferred`: Runtime Core derives a conclusion.

Minimum fields: observation_id, classification, source, kind, subject_id, incarnation_id, value_json, observed_at.

A reported observation cannot directly commit a terminal Task state.

## Persistence

V1 uses SQLite WAL.

Initial durable tables:
- agents
- tasks
- resources
- resource_claims
- liveliness_leases
- commands
- command_receipts
- events
- observations
- task_feedback

Transactions must keep state mutation and its corresponding event/receipt consistent.

## Supervisor and adapter contract

Checkpoint A uses the smallest adapter contract needed to prove one restart-safe external execution. Phase 3 adds control operations only when their owning runtime semantics exist.

After Task 5.2 the start contract is bound to an explicit execution context:

```python
@dataclass(frozen=True)
class AdapterExecutionContext:
    task: ActionTask
    worktree: ResourceBinding

class AgentAdapter(Protocol):
    async def start_task(self, context: AdapterExecutionContext) -> AdapterExecution: ...
    async def cancel_task(self, task: ActionTask) -> AdapterCancellation: ...
    async def observe_task(self, task: ActionTask) -> AdapterObservation: ...
```

The Supervisor creates this context only from Runtime Core projections after the Task start command has been accepted. The worktree binding is therefore the authoritative active `worktree` ResourceClaim for that Task, not an adapter/UI supplied path.

Cancellation is two-phase and remains Runtime Core authoritative:

```text
running
-> Runtime Core accepts cancellation request
-> cancelling
-> adapter cancel effect
-> trusted adapter.cancelled observation
-> Runtime Core accepts terminal cancellation
-> cancelled + transactional resource release
```

A replayed cancellation request while the Task is still `cancelling` is UNKNOWN with respect to the external cancel effect and must not blindly call the adapter again. A reported observation cannot confirm cancellation.

Start and cancel dispatch share the same external-effect fence. Runtime Core persists the accepting command and Task transition before invoking the adapter. If adapter dispatch later times out or loses transport, retrying the same Supervisor operation replays the durable command; while the Task remains non-terminal, Supervisor raises `ExternalEffectUnknownError` instead of invoking the external effect again. ResourceClaims remain held until reconciliation proves a terminal outcome.

Process/liveliness observation is deliberately three-state:

```text
alive=True,  lost=False  -> this adapter proves the current subprocess is live
alive=False, lost=True   -> this adapter proves the subprocess exited unexpectedly
alive=False, lost=False  -> UNKNOWN; do not renew and do not fail the Task
```

The provider-local process registry is keyed by `task_id + incarnation_id` and is only an observation aid; it is not durable Runtime Core state. A missing registry entry after restart therefore yields UNKNOWN rather than fabricated loss.

Supervisor acquires a liveliness lease for each newly accepted execution and renews it only after an `alive=True` observation. Lease expiry alone is never terminal evidence. After expiry, an explicit `lost=True` observation can be recorded as trusted `agent-adapter / adapter.lost` evidence; that evidence must match the Task and its durable `incarnation_id` before Runtime Core accepts `running -> failed`. Reported text cannot commit failure.

Configure/stop remain deferred until an owning V1 transition requires them. V1 does not add empty speculative control methods.

The first real provider adapter is `CodexExecAdapter`. It runs `codex exec --json --ephemeral --sandbox workspace-write -C <bound-worktree> <task-title>` and normalizes provider JSONL into generic `AdapterFeedback` plus `{"text": ...}` result data. Provider thread ids, raw event types, usage payloads and provider lifecycle state are not written into Runtime Core. The adapter tracks only its own live subprocesses in memory, cancels only the matching Task incarnation, and exposes conservative alive/lost/UNKNOWN observations to Supervisor.

## First vertical slice

```text
create Agent
-> configure
-> activate
-> create Task
-> create worktree Resource
-> claim Resource
-> run FakeAgentAdapter
-> record feedback
-> succeed Task
-> release Resource
-> close Runtime
-> reopen same DB
-> reconstruct Agent/Task/Claim/Event state
```

Acceptance criteria:
- agent transition rules are enforced,
- Task reaches succeeded only through Runtime Core,
- feedback is durable,
- exclusive claim is released on success,
- reopening SQLite returns identical terminal state,
- event ledger explains each accepted transition,
- same command id replay does not duplicate events/effects,
- conflicting exclusive claim is rejected,
- invalid lifecycle transition is rejected.

## Required tests before Checkpoint A

- lifecycle unit/property tests
- duplicate command-id replay test
- command-id payload-conflict test
- resource-claim conflict test
- action feedback/result persistence test
- restart recovery integration test
- event/state consistency assertions

Use pytest; use Hypothesis where state-machine coverage adds value.

## Local operator execution boundary

The production FastAPI daemon owns one process-local `RuntimeCore`, one `Supervisor`, and one `CodexExecAdapter` for the daemon lifespan.

Rules:
- Runtime Core remains the only durable lifecycle/resource/evidence authority,
- `POST /tasks/{task_id}/run` delegates only to `Supervisor.run_task`,
- `POST /tasks/{task_id}/cancel` delegates only to `Supervisor.cancel_task`,
- both routes reuse the same process-local adapter registry so cancellation can target the exact subprocess started by the daemon,
- API responses are fresh Runtime Core Task projections after Supervisor returns,
- direct Runtime Core execution/evidence mutation routes (`start`, `succeed`, `fail`, `cancel-confirm`) are not exposed,
- restarting the daemon may lose provider-local process handles, but it does not lose or redefine durable Task/resource/lease/evidence state.

The browser and generated TypeScript client call these routes but own no execution state machine.

## Still-deferred V1 scope

Checkpoint B and Checkpoint C admitted the thin FastAPI adapter, the browser Runtime Inspector, and one real Codex provider adapter; later audited phases added Topic controls plus Task Run/Cancel controls without moving authority out of Runtime Core. The following remain deferred until evidence or a later explicit plan requires them:

- polished Mission Control controls,
- additional model-provider adapters,
- Redis/NATS/Kafka/Zenoh,
- remote mesh,
- multi-tenant server,
- Behavior Tree workflow DSL,
- Open-RMF-style bidding,
- distributed consensus,
- Rust sidecar,
- IDE replacement,
- automatic planning/scheduling,
- first-class persisted/operator Goal objects,
- first-class persisted/operator Artifact objects,
- an operator reconciliation/recovery surface for UNKNOWN external effects, including stranded `running` or `cancelling` Tasks after provider/transport identity is lost.

All planned first-class V1 kernel primitives and the supported local Run/Cancel operator path are now implemented and independently audited through Phase 8. UNKNOWN effects remain deliberately conservative and ownership-preserving; explicit reconciliation/recovery, Goal/Artifact product objects, and distributed transport are deferred post-V1 scope.

## Completion evidence

Checkpoint A is accepted only from executable tests plus an independent Orca audit of code/architecture and divergence from `FOUNDATION_V0.md` and this spec.
