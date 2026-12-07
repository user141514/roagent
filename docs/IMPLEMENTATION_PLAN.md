# Implementation Plan — Runtime V1

## Why chain

Current action
→ prove one restart-safe Action execution
→ establishes lifecycle + ownership + persistence kernel
→ allows real agents and APIs to sit on one authoritative runtime
→ enables the product promise: simple outside, rigorous inside.

## Phase 0 — Repository bootstrap

- [x] Initialize root Git repository at `E:\\roagent`.
- [x] Keep frontend references ignored/read-only.
- [x] Add project engineering contract and authoritative runtime spec.
- [x] Establish Python/uv/pytest project skeleton.

Checkpoint evidence:
- clean Git status after commit
- tests can run in isolated environment

## Phase 1 — Kernel Slice A: lifecycle + command ledger

### Task 1.1 — Persistence bootstrap ✅
Implement SQLite connection, WAL, schema initialization and transactional repository boundary.

Acceptance:
- DB initializes from empty path
- reopening preserves rows
- schema initialization is idempotent

### Task 1.2 — Command ledger and replay ✅
Implement stable `command_id`, payload fingerprint, receipts and replay/conflict semantics.

Acceptance:
- same command id + same payload returns same receipt
- no duplicate transition event
- same command id + different payload is rejected

### Task 1.3 — ManagedAgent lifecycle ✅
Implement legal transitions only through Runtime Core.

Acceptance:
- legal transitions commit state + event
- illegal transitions have no effect

Checkpoint micro-test:
- create -> configure -> activate persists across restart

## Phase 2 — Kernel Slice B: Task + Resource Claim + Fake Adapter

### Task 2.1 — ActionTask success path ✅
Implement only pending → running → succeeded for the first restart-safe slice. Cancellation and failure transitions remain Phase 3 work.

### Task 2.2 — Worktree ResourceClaim ✅
Implement one exclusive unreleased claim per resource.

### Task 2.3 — FakeAgentAdapter + Supervisor ✅
Execute one deterministic task with durable feedback and result.

### Task 2.4 — Release and restart recovery ✅
Release the worktree claim on terminal success and reopen the DB.

Acceptance:
- complete the first vertical slice in `docs/RUNTIME_V1_SPEC.md`

## Checkpoint A — Mandatory Orca audit ✅ PASS / ON_PLAN

Launch an independent read-only Orca reviewer.

Audit 1 — architecture/code:
- state ownership
- lifecycle legality
- idempotency
- persistence transaction boundaries
- resource conflicts
- process/incarnation semantics
- adapter bypass paths

Audit 2 — plan drift:
- compare diff to `FOUNDATION_V0.md`
- compare diff to `docs/RUNTIME_V1_SPEC.md`
- flag V2/future concepts that leaked in
- identify code that should be deleted/deferred

Do not begin Phase 3 until blocking findings are resolved or the spec is deliberately changed.

## Phase 3 — Failure and liveness semantics

### Task 3.1 — Task cancellation + cancel adapter control ✅
Cancellation is an explicit two-phase Runtime Core transition:
- running -> cancelling through a durable cancellation-request command,
- external adapter cancellation is fenced against replay,
- only trusted incarnation-bound `adapter.cancelled` evidence can commit cancelling -> cancelled,
- terminal cancellation releases active ResourceClaims transactionally.

The adapter contract gains `cancel_task` here. Configure/stop stay deferred; `observe_task` is added only in Task 3.3 when process-loss semantics exist. Do not add speculative no-op methods.

### Task 3.2 — Liveliness lease ✅
Introduce a durable Task-execution lease with:
- stable holder + incarnation binding,
- finite expiry and explicit renewal,
- no renewal after expiry,
- one active lease per Task,
- transactional release on terminal Task transitions,
- restart-safe reconstruction.

Lease expiry is only a liveness fact in this task; Task 3.3 owns the process-loss observation and failsafe transition built on top of it.

### Task 3.3 — Simulated process loss ✅
Fake adapter can explicitly disappear. On an expired liveliness lease, Supervisor performs one adapter observation. Only an explicit `lost=True` observation is converted into trusted, incarnation-bound `adapter.lost` evidence; lease expiry alone never fails a Task. Runtime Core accepts `running -> failed` only from that evidence and releases active ResourceClaims plus liveliness leases transactionally. Restart reconstruction preserves the failed terminal state and its evidence.

### Task 3.4 — Unknown external effect ✅
Transport timeout after external start/cancel dispatch is treated conservatively as UNKNOWN:
- the owning Runtime Core command/transition is durable before adapter dispatch,
- restart/retry replays that same command instead of accepting another execution,
- Supervisor raises `ExternalEffectUnknownError` and does not invoke the adapter again,
- active ResourceClaims remain held while the effect is unresolved.

No additional UNKNOWN state machine is introduced; the durable command receipt plus Task state/incarnation are the replay fence.

## Checkpoint B — Mandatory Orca audit ✅ PASS / ON_PLAN

Independent read-only Orca audits at candidate `563e0cc` found no correctness blocker and no plan drift. Evidence and non-blocking risks are recorded in `audits/CHECKPOINT_B_STATUS.md`.

Phase 4 is unblocked.

## Phase 4 — Minimal operator surfaces

Only after Checkpoint B:

### Task 4.1 — Basic CLI ✅
A thin stdlib `argparse` adapter is available as `roagent`:
- create/configure/activate ManagedAgents,
- create Tasks,
- create/claim Resources,
- inspect Tasks, leases and event history,
- structured JSON output,
- optional explicit `command_id` for mutation replay tests.

The CLI never touches SQLite directly and does not expose `task start/succeed/fail/cancel-confirm`; execution and terminal evidence paths remain Supervisor/Runtime Core owned.

### Task 4.2 — FastAPI adapter ✅
A thin FastAPI transport adapter now exposes the same safe operator surface as the CLI: agent setup, Task creation/inspection, Resource creation/claim, lease inspection, event history and health. Requests optionally carry durable `command_id` values; runtime-domain errors are translated to HTTP status/detail without duplicating business state. The adapter owns no lifecycle state and never touches SQLite directly. Direct execution/terminal-evidence routes remain intentionally absent.

### Task 4.3 — OpenAPI-generated TypeScript client ✅
FastAPI's live OpenAPI schema is exported deterministically to `frontend/openapi.json`; `openapi-typescript` generates `src/runtime-client/schema.d.ts`, and `openapi-fetch` supplies a thin typed client. The generated schema is bound to the exact OpenAPI snapshot with a SHA-256 header, and pytest checks both schema freshness and that direct execution/terminal-evidence routes remain absent. TypeScript is compiled in strict/no-emit mode.

### Task 4.4 — Minimal browser inspector ✅
A read-only React/Vite inspector uses only the generated OpenAPI client. It exposes Runtime health, Task lookup and event-history lookup; there are no mutation controls. Vite dev/preview proxies the read-only API paths to the local Runtime API on `127.0.0.1:8000`. `roagent serve` starts the FastAPI adapter through uvicorn without adding a new state owner. Production build and strict TypeScript checks are required acceptance evidence.

No polished Mission Control UI until runtime semantics are stable.

## Phase 5 — First real agent adapter

Checkpoint B and the minimal operator surfaces unblock one real provider integration. Keep provider-specific process/session details outside Runtime Core.

### Task 5.1 — Single worktree execution binding ✅
Runtime Core now enforces at most one active `worktree` ResourceClaim per Task, rejects a second worktree claim transactionally, fails closed if historical state somehow contains multiple active worktrees, and exposes `get_task_worktree_binding(task_id)` as a read-only projection containing the exact claim/resource/locator needed by Supervisor.

### Task 5.2 — Adapter execution context + Codex exec start/result ✅
Supervisor now constructs an explicit `AdapterExecutionContext` from the started ActionTask plus Runtime Core's authoritative single-worktree binding and passes only that context into `AgentAdapter.start_task`. `CodexExecAdapter` runs `codex exec --json --ephemeral --sandbox workspace-write` in that bound worktree, accepts the current Codex JSONL contract including transient error/reconnect events, requires a final `agent_message` plus `turn.completed`, and normalizes provider output into generic feedback/result data. Provider event/session types do not enter Runtime Core.

### Task 5.3 — Codex cancel/observe + process registry + lease renewal ✅
`CodexExecAdapter` now keeps a provider-local registry keyed by `task_id + incarnation_id` for the subprocess it actually spawned. `observe_task` is intentionally three-state through `AdapterObservation`: `alive=True` means this process is currently proven live, `lost=True` means an unexpected exit is proven, and both false means UNKNOWN. A missing registry entry is UNKNOWN, never fabricated loss. Cancellation terminates only the matching live subprocess and waits for an explicit exit receipt; timeout remains conservative UNKNOWN.

Supervisor acquires the existing liveliness lease for each accepted execution and renews it only after `observe_task` returns `alive=True`. UNKNOWN or loss never extends the lease. Existing Runtime Core terminal transitions still release ResourceClaims and leases transactionally.

### Task 5.4 — Real Codex vertical smoke ✅
A bounded real Codex 0.149.1 execution ran in an Orca-created disposable worktree using the production `CodexExecAdapter`. It wrote only the requested marker file, produced the expected normalized result, renewed its liveliness lease 29 times from explicit alive observations, committed `adapter.result` evidence, reached `succeeded`, released ResourceClaim + lease, and reconstructed the same terminal/evidence/release state after reopening SQLite. Evidence is recorded in `audits/CODEX_VERTICAL_SMOKE.md`.

## Checkpoint C — Mandatory independent audit ✅ PASS / ON_PLAN

Independent read-only Orca audits at candidate `cffcfdf` found no correctness blocker and no plan drift. Evidence and non-blocking deferrals are recorded in `audits/CHECKPOINT_C_STATUS.md`.

Another provider or richer Mission Control is no longer blocked by this gate, but neither is the shortest remaining V1 kernel gap.

## Phase 6 — Topic / Channel durable delivery

The remaining first-class V1 kernel primitive is local Topic / Channel messaging. Keep it inside the existing Runtime Core + SQLite command/event model; do not introduce Redis, NATS, Zenoh, a second lifecycle owner, or a second transport daemon.

### Task 6.1 — Topic identity, policy and declared subscriptions ✅
Runtime Core now owns stable Topic identity, unique names, payload-schema identifiers, explicit V1 ChannelPolicy metadata and durable ManagedAgent subscriptions. At most one active subscription exists per Topic/Agent pair; unsubscribe preserves history and allows later resubscribe. All mutations use the existing command/receipt/event transaction gate, and subscription state never mutates Agent or Task lifecycle state. No message/delivery/wakeup state exists yet.

### Task 6.2 — Reliable retained publish + per-subscriber delivery ✅
Publishing is now a Runtime Core command for `reliable + retained` Topics. One accepted publish transactionally creates one durable TopicMessage plus one TopicDelivery for every active declared subscriber observed in the same transaction. Command replay returns the original message/delivery ids and never duplicates fan-out; inactive historical subscriptions are excluded, and zero-subscriber publish still retains the message. Unsupported best-effort/volatile semantics fail closed until Task 6.4.

### Task 6.3 — Delivery acknowledgement + restart semantics ✅
Runtime Core now exposes subscriber-bound delivery acknowledgement and a pending-delivery projection. First acknowledgement writes one timestamp/event; command replay returns the original receipt, and later acknowledgement under a new command id is an idempotent no-op without duplicate events. Removing a subscription after publish does not invalidate an existing delivery, and pending/acknowledged state reconstructs after restart without touching Agent or Task lifecycle state.

### Task 6.4 — V1 ChannelPolicy enforcement ✅
The planned local policy subset is now enforced without a new daemon or transport: reliable Topics create durable per-subscriber deliveries; best-effort Topics create no durable delivery; retained history honors keep-all/keep-last depth while volatile history is empty; TTL removes messages from retained/pending projections and rejects late acknowledgement without deleting audit rows; deadline is a restart-safe read-only projection derived from Topic creation or the last publish. None of these message-routing states infer Agent or Task lifecycle transitions.

### Task 6.5 — In-process wakeup projection ✅
Runtime Core now accepts an optional in-process Topic wakeup sink and emits `TopicWakeup` values only after a newly accepted publish command has committed. Reliable wakeups carry the durable `delivery_id`; best-effort wakeups carry no delivery and remain lossy. Command replay emits no duplicate wakeup, listener failures cannot roll back committed message/delivery state, and restart does not replay historical wakeups. `InProcessTopicWakeupHub` stores only live listener bindings; SQLite TopicMessage/TopicDelivery state remains authoritative.

## Checkpoint D — Mandatory independent audit ✅ PASS / ON_PLAN

Independent read-only Orca audits at candidate `1433d4b` found no correctness blocker and no plan drift. Evidence and non-blocking risks are recorded in `audits/CHECKPOINT_D_STATUS.md`.

Local Topic / Channel V1 is now an audited kernel primitive.

## Phase 7 — Topic operator surfaces

Keep the existing single-owner architecture. Distributed transport remains deferred.

### Task 7.1 — CLI + FastAPI Topic controls ✅
CLI and FastAPI now expose only Runtime Core-owned Topic operations and projections: create/show Topic, subscribe/unsubscribe, publish, inspect subscriptions and retained history, inspect deadline status and pending deliveries, and acknowledge delivery. Mutations retain durable `command_id` semantics, Topic/Subscription/Delivery not-found errors map through the existing domain error contract, and neither adapter stores message state or touches SQLite directly.

### Task 7.2 — Regenerate typed runtime client ✅
The FastAPI OpenAPI snapshot and generated `schema.d.ts` now include the audited Topic/Subscription/Publish/Ack/projection routes. The existing SHA-256 freshness guard remains authoritative, `openapi-typescript` generation succeeds, and the strict TypeScript client typecheck passes.

### Task 7.3 — Minimal Mission Control Topic panel ✅
The existing React/Vite Runtime Inspector now includes a compact Topic/Channel operator panel using only the generated OpenAPI client. It can create/inspect Topics, subscribe/unsubscribe Agents, publish JSON payloads, inspect retained history and deadline status, load pending deliveries and acknowledge them. The browser keeps no authoritative message state; mutations are followed by fresh Runtime API projections. Vite dev/preview proxies only the existing local Runtime API. Strict TypeScript typecheck, production build, Python tests and ruff are all green.

## Phase 8 — Real execution operator path

All V1 kernel primitives and local Topic controls are implemented. The remaining product-level gap is that `Supervisor.run_task/cancel_task` and the real `CodexExecAdapter` are not yet reachable from the supported operator surfaces.

Keep Runtime Core as the only durable authority. FastAPI owns only one process-local Supervisor + Codex adapter for the daemon lifetime so run/cancel requests share the same provider-local process registry.

### Task 8.1 — FastAPI Supervisor run/cancel routes ✅
FastAPI now owns one process-local Supervisor plus one Codex adapter for the daemon lifespan, while Runtime Core remains the only durable authority. `/tasks/{task_id}/run` and `/tasks/{task_id}/cancel` delegate exclusively to Supervisor and then return a freshly read Task projection. Tests may inject a FakeAgentAdapter, proving the route boundary without bypassing the Supervisor contract. Direct Runtime Core start/succeed/fail/cancel-confirm evidence routes remain absent.

### Task 8.2 — Regenerate typed runtime client ✅
The OpenAPI snapshot and generated TypeScript schema now include the Supervisor-owned `/tasks/{task_id}/run` and `/tasks/{task_id}/cancel` routes. SHA-256 freshness checks, strict TypeScript typecheck and the full Python suite are green.

### Task 8.3 — Runtime Inspector Run / Cancel controls ✅
The existing Task inspector now exposes Run and Cancel buttons backed only by the generated Supervisor routes. Each operation replaces the displayed state with the returned authoritative TaskView; the browser owns no execution state machine. Cancel remains available while a Run request is in flight, and provider/runtime legality is enforced by the backend. Strict TypeScript typecheck, production build, Python tests and ruff are green.

### Task 8.4 — Bounded real operator-path smoke ✅
A production `roagent serve` daemon drove one real Codex Task through `POST /tasks/{task_id}/run` in an Orca-created disposable worktree. Codex created only the requested marker file, Runtime Core committed `succeeded` plus `adapter.result` evidence, released the worktree ResourceClaim and liveliness lease, and a fresh daemon process reconstructed the same terminal Task/result/evidence from the same SQLite database. Evidence is recorded in `audits/OPERATOR_PATH_SMOKE.md`. Distributed transport, workflow/session abstractions and additional providers remain deferred.

## Checkpoint E — V1 final acceptance audit ✅ PASS / ON_PLAN

The complete V1 code/architecture audit returned **PASS** at `1d2a225`. The first plan-drift audit found three documentation/scope-closure blockers; `c631ba6` fixed those without changing product code. An independent **OMP** re-audit then returned **ON_PLAN**.

Final executable evidence after remediation:
- Python full suite: **98 passed**,
- ruff: clean,
- strict TypeScript typecheck: passed,
- Vite production build: passed,
- diff check: clean.

Evidence is recorded in `audits/CHECKPOINT_E_STATUS.md`.

**RoAgent V1 is accepted and complete at the stated boundary.** Post-V1 work requires a new explicit plan rather than silently expanding this V1 scope.

## Phase 9 — V1.1 stranded-execution reconciliation

Authority: `docs/RUNTIME_V1_1_RECOVERY_SPEC.md`.

This is the first explicit post-V1 slice. It closes the highest-leverage operational gap left by Checkpoint E: a Task can remain safely fenced but indefinitely stranded after an external effect becomes UNKNOWN.

### Task 9.1 — Runtime Core reconciliation command ✅

Add one explicit Runtime Core command for stranded `running` / `cancelling` Tasks.

Acceptance:
- exact current incarnation required,
- explicit external-quiescence attestation required,
- `running -> failed`,
- `cancelling -> cancelled`,
- no reconciliation-to-success path,
- operator attestation is durable and incarnation-bound,
- claims + leases release transactionally,
- command replay is idempotent,
- restart reconstructs the terminal state.

### Task 9.2 — CLI + FastAPI reconciliation surfaces ✅

Expose only the Runtime Core command through thin adapters. Keep generic
`start/succeed/fail/cancel-confirm` routes absent.

Acceptance:
- stale incarnation and illegal-state errors are surfaced without side effects,
- OpenAPI describes the bounded recovery request,
- CLI requires an explicit quiescence-confirmation flag.

### Task 9.3 — Runtime Inspector reconciliation control ✅

Add a deliberate recovery action to the existing Task inspector. Display the
current state and incarnation, require explicit confirmation, submit the
Runtime Core-backed API command, and replace local display state from the
returned authoritative Task projection.

### Checkpoint F — Post-V1 recovery audit ✅ PASS / ON_PLAN

Independent OMP review found no correctness blocker and no plan drift.

Audit coverage included:
- stale-incarnation recovery,
- accidental reconciliation of a live execution,
- duplicate command replay,
- resource/lease release atomicity,
- adapter/UI bypass,
- any path that can fabricate `succeeded`,
- scope drift beyond `docs/RUNTIME_V1_1_RECOVERY_SPEC.md`.

Independent executable evidence:
- targeted recovery/API/CLI checks: **20 passed**,
- full Python suite: **105 passed**,
- ruff: clean,
- strict TypeScript typecheck: passed,
- Vite production build: passed,
- diff check: clean.

Evidence is recorded in `audits/CHECKPOINT_F_STATUS.md`.

The V1.1 stranded-execution recovery slice is accepted and complete at its
stated boundary.

## Phase 10 — V1.2 first-class Goal intent

Authority: `docs/RUNTIME_V1_2_GOAL_SPEC.md`.

Goal is the next product-layer object because it is upstream of planning,
Mission Control and Artifact ownership. Keep this slice intentionally below
planner/workflow semantics.

### Task 10.1 — Schema V2 migration + Goal persistence ✅

Add schema version 2 with durable Goals and nullable Task→Goal binding.

Acceptance:
- new databases bootstrap directly at v2,
- existing v1 databases migrate atomically to v2,
- existing Task rows remain intact with `goal_id = NULL`,
- migration failure does not leave a half-upgraded database,
- Goal create/get/list are command/event backed and restart safe.

### Task 10.2 — Task→Goal binding + Goal task projection ✅

Add optional `goal_id` to Task creation and Task projections.

Acceptance:
- binding an existing Goal succeeds,
- missing Goal is rejected transactionally,
- unbound Task behavior remains unchanged,
- one Task has at most one Goal,
- Goal→Task projection survives restart,
- Task terminal transitions never mutate Goal state.

### Task 10.3 — CLI + FastAPI + generated client ✅

Expose only Runtime Core Goal commands/projections through thin adapters.

Acceptance:
- CLI supports Goal create/show/list/tasks and `task create --goal-id`,
- FastAPI exposes create/list/show/Goal-task projection,
- OpenAPI snapshot and generated TypeScript schema remain fresh,
- no planner/scheduler/lifecycle surface leaks in.

### Task 10.4 — Minimal Runtime Inspector Goal panel ✅

Add a compact Goal panel using only the generated Runtime API.

Acceptance:
- create a Goal,
- inspect a Goal,
- list Tasks belonging to it,
- browser owns no Goal lifecycle or completion state,
- live localhost smoke proves the operator path.

### Checkpoint G — V1.2 Goal audit ✅ PASS / ON_PLAN

Independent OMP review found no correctness blocker and no plan drift.

Audit coverage included:
- schema v1→v2 data preservation and rollback,
- duplicate Goal command replay,
- missing/stale Goal binding,
- automatic Goal completion inference,
- Task/Goal ownership confusion,
- UI/API bypass,
- planner/workflow scope leakage.

Independent executable evidence:
- targeted Goal/API/CLI checks: **29 passed**,
- full Python suite: **119 passed**,
- Ruff: clean,
- strict TypeScript typecheck: passed,
- Vite production build: passed,
- diff check: clean.

Live browser evidence is recorded in `audits/GOAL_OPERATOR_SMOKE.md`.
Independent audit evidence is recorded in `audits/CHECKPOINT_G_STATUS.md`.

The V1.2 first-class Goal intent slice is accepted and complete at its
stated boundary.

## Phase 11 — V1.3 first-class Artifact references

Authority: `docs/RUNTIME_V1_3_ARTIFACT_SPEC.md`.

Artifact closes the remaining beginner-facing product object while preserving
the existing separation between execution result, evidence, resource ownership
and user-visible durable output references.

### Task 11.1 — Schema V3 migration + Artifact persistence ✅

Add schema version 3 with durable Artifact references bound to existing Tasks.

Acceptance:
- new databases bootstrap directly at v3,
- existing v2 databases migrate atomically to v3,
- existing Goal/Task/runtime rows remain unchanged,
- migration failure leaves the v2 database intact,
- Artifact create/get are command/event backed and restart safe,
- name/kind/locator are trimmed and non-empty.

### Task 11.2 — Task→Artifact projection + lifecycle isolation ✅

Add Task→Artifact projection and explicitly prove Artifact state does not become
execution or evidence state.

Acceptance:
- missing Task Artifact creation is rejected transactionally,
- one Task may have many Artifacts,
- Task→Artifact projection survives restart,
- Artifact creation on pending Task leaves it pending,
- Artifact creation on terminal Task leaves terminal state/result unchanged,
- Artifact rows cannot satisfy terminal Task evidence gates,
- Artifact registration does not mutate Goal, ResourceClaim, Lease, Topic or
  Agent lifecycle state.

### Task 11.3 — CLI + FastAPI + generated client ✅

Expose only Runtime Core Artifact reference commands/projections.

Acceptance:
- CLI supports Artifact create/show/task,
- FastAPI exposes create/show/Task-artifact projection,
- OpenAPI snapshot and generated TypeScript schema remain fresh,
- no content upload/download, filesystem discovery or provenance surface leaks
  in.

### Task 11.4 — Minimal Runtime Inspector Artifact panel ✅

Add a compact Artifact panel using only the generated Runtime API.

Acceptance:
- register an Artifact reference for a Task,
- inspect an Artifact,
- list Artifacts belonging to a Task,
- browser owns no Artifact registry or existence truth,
- live localhost smoke proves the operator path.

### Task 11.5 — Mission Control shell rebase ✅

Replace the page-long Runtime Inspector presentation with the previously selected
reference-driven product shell while preserving the generated Runtime API and
Runtime Core authority.

Design authority: `frontend/DESIGN.md`.

Reference inputs:
- Vercel Chatbot for product shell/sidebar/workspace composition,
- shadcn/ui for visual primitives,
- assistant-ui + tool-ui for agent/action presentation,
- refine for dense operational inspector patterns.

Acceptance:
- left product navigation + center active workspace + right authoritative inspector,
- only one product domain is primary in the center at a time,
- raw JSON/protocol detail is diagnostic rather than the main product surface,
- Goal/Task/Artifact/Channel/Event actions remain API-backed,
- browser owns presentation state only,
- desktop and narrow-layout real-browser QA pass,
- strict TypeScript typecheck and Vite production build pass.

Evidence is recorded in `audits/MISSION_CONTROL_SHELL_QA.md`.

### Checkpoint H — V1.3 Artifact audit ✅ PASS / ON_PLAN

Independent OMP review found no correctness blocker and no plan drift.

Audit coverage included:
- schema v2→v3 preservation and rollback,
- duplicate Artifact command replay,
- missing Task association,
- Artifact-as-terminal-evidence bypass,
- Task/Artifact/Resource ownership confusion,
- UI/API direct persistence or duplicated truth,
- file-store/provenance/workflow scope leakage,
- Mission Control presentation-state versus Runtime Core durable authority.

Independent executable evidence:
- targeted Artifact/API/CLI/codegen checks: **19 passed**,
- full Python suite: **135 passed**,
- Ruff: clean,
- strict TypeScript typecheck: passed,
- Vite production build: passed,
- diff check: clean.

Artifact browser evidence is recorded in `audits/ARTIFACT_OPERATOR_SMOKE.md`.
Mission Control visual evidence is recorded in
`audits/MISSION_CONTROL_SHELL_QA.md`.
Independent audit evidence is recorded in `audits/CHECKPOINT_H_STATUS.md`.

The V1.3 first-class Artifact reference slice is accepted and complete at its
stated boundary.

## Phase 12 — V1.4 operator inventories

Authority: `docs/RUNTIME_V1_4_INVENTORY_SPEC.md`.

This slice removes opaque-id memorization from normal Mission Control browsing
without adding a new state owner or orchestration policy.

### Task 12.1 — Runtime Core inventory projections ✅

Add deterministic read-only inventories for Agents, Tasks, Artifacts and Topics.

Acceptance:
- `list_agents`, `list_tasks`, `list_artifacts`, `list_topics`,
- creation-order + stable-id ordering,
- reads emit no command/receipt/event,
- restart returns the same projections,
- existing lifecycle/mutation behavior is unchanged.

### Task 12.2 — CLI + FastAPI + generated client ✅

Expose only the Runtime Core inventory projections.

Acceptance:
- CLI supports Agent show/list, Task list, Artifact list and Topic list,
- FastAPI exposes Agent show/list plus Task/Artifact/Topic list routes,
- OpenAPI snapshot and generated TypeScript schema remain fresh,
- no write path is added by the inventory layer.

### Task 12.3 — Mission Control browse-first object selection ✅

Replace normal opaque-id lookup as the primary Goal/Task/Artifact/Channel flow.

Acceptance:
- each workspace shows authoritative inventory rows/cards,
- selecting an item loads the existing detail projection,
- exact-id lookup remains secondary diagnostic fallback,
- Agent inventory stays informational/relational rather than a beginner
  lifecycle-control workspace,
- frontend inventory arrays are disposable read projections only,
- desktop/narrow browser QA passes.

### Checkpoint I — V1.4 inventory audit ✅ PASS / ON_PLAN

Independent OMP review found no correctness blocker and no plan drift.

Audit coverage included:
- inventory reads accidentally writing durable state,
- projection/order divergence from single-object getters,
- frontend inventory cache becoming effective truth,
- inventory selection triggering hidden lifecycle actions,
- accidental Agent-management/planner scope expansion,
- stale OpenAPI/generated-client contracts.

Independent executable evidence:
- targeted inventory/API/CLI/codegen checks: **6 passed**,
- full Python suite: **138 passed**,
- Ruff: clean,
- Vite production build: passed,
- diff check: clean.

Live browse-first browser evidence is recorded in
`audits/INVENTORY_BROWSE_SMOKE.md`.
Independent audit evidence is recorded in `audits/CHECKPOINT_I_STATUS.md`.

The V1.4 operator-inventory slice is accepted and complete at its stated
boundary.

## Phase 13 — V1.5 proven pre-dispatch execution failure

Authority: `docs/RUNTIME_V1_5_PREDISPATCH_FAILURE_SPEC.md`.

This slice fixes the first execution-correctness gap exposed by preparing the
Mission Control Task-creation flow: an adapter-proven local preflight rejection
must not leave a Task falsely `running`.

### Task 13.1 — Adapter rejection contract + Runtime evidence ✅

Add provider-independent `AdapterStartRejected` and incarnation-bound observed
`adapter.start_rejected` evidence.

Acceptance:
- signal means no external effect was dispatched,
- evidence is observed / agent-adapter / current incarnation,
- malformed/reported/wrong-incarnation evidence is inadmissible,
- existing adapter.lost evidence remains unchanged.

### Task 13.2 — Supervisor deterministic pre-dispatch failure closure ✅

Catch only `AdapterStartRejected` during run execution.

Acceptance:
- record start-rejected evidence,
- Runtime Core transitions running -> failed,
- active claims and leases release atomically,
- the original rejection is still surfaced to the caller,
- restart reconstructs failed state,
- TimeoutError/unknown behavior remains unchanged and ownership-preserving.

### Task 13.3 — Codex preflight mapping ✅

Map only proven before-spawn Codex validation failures.

Acceptance:
- invalid task/worktree identity rejects before spawn,
- unsupported resource kind rejects before spawn,
- missing/non-directory worktree rejects before spawn,
- duplicate process identity remains conservative and is not classified as
  pre-dispatch rejection,
- timeout/non-zero exit behavior is unchanged.

### Checkpoint J — V1.5 execution-failure audit ✅ PASS / ON_PLAN

Independent OMP review found no correctness blocker and no plan drift.

Audit coverage included:
- false conversion of UNKNOWN into deterministic failure,
- adapter exception directly mutating Task state,
- stale/wrong-incarnation/malformed failure evidence,
- resource/lease release atomicity,
- timeout regression or accidental retry,
- duplicate/unknown process identity classification,
- provider-specific exception leakage into Runtime Core.

Independent review evidence:
- targeted execution boundary checks before review: **20 passed**,
- full Python suite before review: **144 passed**,
- Ruff: clean,
- diff check: clean.

The reviewer identified one non-blocking evidence gap: explicit malformed-value
and wrong-incarnation start-rejected tests were missing. That gap was closed
with test-only commit `4843c60`.

Final executable evidence:
- targeted execution boundary checks: **22 passed**,
- full Python suite: **146 passed**,
- Ruff: clean,
- strict TypeScript typecheck: passed,
- Vite production build: passed,
- diff check: clean.

Independent audit evidence is recorded in `audits/CHECKPOINT_J_STATUS.md`.

The V1.5 proven pre-dispatch failure slice is accepted and complete at its
stated boundary.

## Phase 14 — V1.6 canonical worktree ownership

Authority: `docs/RUNTIME_V1_6_WORKTREE_IDENTITY_SPEC.md`.

This slice closes a physical-resource identity hole discovered before adding
user-facing runnable-Task provisioning: equivalent local path strings must not
create independently claimable ownership domains for one real worktree.

### Task 14.1 — Canonical worktree claim identity ✅

Add a private local canonicalization helper used only by Runtime Core claim
acceptance.

Acceptance:
- separator aliases canonicalize to one ownership key,
- `.` / `..` aliases canonicalize,
- platform case normalization is applied,
- missing final paths remain representable,
- non-worktree Resource kinds retain exact identity behavior.

### Task 14.2 — Alias-aware exclusive claim gate ✅

Reject a worktree claim when any active claimed worktree resolves to the same
canonical local identity.

Acceptance:
- check runs inside the same Runtime Core write transaction as claim insertion,
- conflict raises `ResourceConflictError`,
- alias-conflict rejection creates no claim/event side effect,
- existing exact-resource and one-worktree-per-Task gates remain unchanged,
- distinct worktrees remain independently claimable,
- restart preserves exclusivity.

### Checkpoint K — V1.6 worktree-identity audit ✅ PASS / ON_PLAN

The first OMP audit correctly failed the slice because an active legacy
relative locator could be reinterpreted under a different process CWD after
restart.

The correction now:
- rejects new relative worktree claims,
- treats active legacy relative worktree claims as identity-unknown and blocks
  new worktree ownership until release,
- keeps canonical alias comparison + claim insertion in one
  `BEGIN IMMEDIATE` transaction,
- preserves non-worktree Resource semantics,
- keeps the bilingual/art-direction requirement on its own UI branch.

Independent re-audit evidence:
- full Python suite: **152 passed**,
- explicit prior-blocker regression: **1 passed**,
- Ruff via `uv run`: clean,
- strict TypeScript typecheck: passed,
- Vite build: passed,
- branch-range diff check: clean.

Independent audit evidence is recorded in `audits/CHECKPOINT_K_STATUS.md`.

The V1.6 canonical local worktree-ownership slice is accepted and complete at
its stated boundary.

## Phase 15 — V1.7 runnable Task provisioning

Authority: `docs/RUNTIME_V1_7_TASK_PROVISIONING_SPEC.md`.

This slice closes the first beginner-facing execution-preparation flow:
Goal + Task instruction + local workspace becomes one durable runnable PENDING
Task without requiring the user to manually create Agent/Resource/Claim state.

### Task 15.1 — Pending Task abandonment ✅

Add an explicit Runtime Core `PENDING -> CANCELLED` abandon path for work that
has never accepted an execution incarnation.

Acceptance:
- only PENDING Tasks may use the path,
- no adapter evidence/cancellation is required,
- active ResourceClaims release in the same transaction,
- no active liveliness lease may be silently normalized,
- terminal event reason is `abandoned_before_execution`,
- command replay is idempotent,
- RUNNING/CANCELLING cancellation semantics remain unchanged.

### Task 15.2 — Atomic runnable-Task provisioning ✅

Add one Runtime Core `provision_task` command.

Acceptance:
- Goal + title + absolute local worktree path are accepted in one command,
- optional explicit ACTIVE Agent is honored,
- exactly one ACTIVE Agent is selected deterministically when no id is supplied,
- zero-Agent first use bootstraps one runtime-managed `Local Agent`,
- existing Agents with zero ACTIVE reject without implicit activation,
- multiple ACTIVE Agents reject without hidden selection,
- canonical worktree Resource is reused when it already exists,
- V1.6 alias/relative ownership rules remain authoritative,
- Task + Resource + Claim + default-Agent bootstrap are one transaction,
- any failure leaves no partial new state/events,
- command replay creates no duplicates,
- provisioning never starts external execution.

### Task 15.3 — CLI + FastAPI + generated client ✅

Expose only thin adapters for provisioning and pending abandonment.

Acceptance:
- FastAPI exposes `POST /tasks/provision` and
  `POST /tasks/{task_id}/abandon`,
- CLI exposes `task provision` and `task abandon`,
- optional Agent selection remains advanced,
- OpenAPI snapshot and generated TypeScript schema stay fresh,
- existing Supervisor-owned `/run` path is unchanged.

### Task 15.4 — Bilingual Mission Control Task flow ✅

Apply the independent bilingual/art-direction baseline preserved on
`feat/bilingual-visual-v1` to the new Task flow.

Acceptance:
- normal form asks for Goal, Task instruction and workspace path,
- normal one-ACTIVE-Agent flow does not expose Agent selection,
- Agent ambiguity is surfaced under Advanced only,
- provisioned PENDING Task shows read-only Agent/worktree binding plus Run and
  Abandon,
- core labels/actions use Chinese primary + concise English secondary text,
- presentation state never becomes lifecycle/resource truth,
- browser smoke proves provision -> browse -> abandon,
- browser/API test with FakeAgentAdapter proves provision -> run,
- desktop and narrow layouts preserve the Mission Control hierarchy.

### Checkpoint L — V1.7 provisioning audit ✅ PASS / ON_PLAN

Independent OMP review found no correctness blocker and no plan drift.

Audit coverage included:
- partial Agent/Task/Resource/Claim/event state after provisioning failure,
- hidden Agent-selection policy,
- canonical worktree identity bypass,
- command replay duplication,
- PENDING abandon touching external execution,
- worktree-claim leaks,
- UI/API compensation or durable ownership truth,
- regression of V1.5 UNKNOWN/pre-dispatch semantics,
- regression of V1.6 worktree ownership,
- bilingual/visual state leaking into Runtime semantics,
- unrelated Electron scope drift.

Independent executable evidence:
- focused provisioning/abandon/resource-claim/UNKNOWN/API/CLI checks:
  **47 passed**,
- full Python suite: **165 passed**,
- Ruff: clean,
- strict TypeScript typecheck: passed,
- Vite production build: passed,
- branch-range diff check: clean.

Real browser evidence is recorded in
`audits/TASK_PROVISIONING_OPERATOR_SMOKE.md`.
Independent audit evidence is recorded in
`audits/CHECKPOINT_L_STATUS.md`.

The V1.7 runnable Task-provisioning slice is accepted and complete at its stated
boundary.

## Phase 16 — Mission Control bilingual visual unification

Authority: `frontend/DESIGN.md`.

This is a presentation-only slice. It completes the bilingual and art-directed
Mission Control requirement across all beginner-facing workspaces without
changing Runtime Core, FastAPI contracts, lifecycle state, resource ownership or
execution semantics.

### Task 16.1 — Consolidate bilingual frontend copy ✅

Move remaining beginner-facing Overview / Goals / Artifacts / Channels / Events /
Inspector strings into the bilingual copy layer.

Acceptance:
- Chinese-primary + concise English-secondary labels on all core workspace
  titles, primary actions, empty states and operational facts,
- user-entered product data is not translated,
- protocol enums/ids remain exact machine values where precision matters,
- local validation/error copy is bilingual,
- business components do not add a second runtime state owner.

### Task 16.2 — Art-directed workspace composition ✅

Bring the remaining workspaces up to the same product-quality visual language as
the V1.7 Task flow.

Acceptance:
- Overview becomes an intentional product landing surface rather than four flat
  admin cards,
- Goal / Artifact / Channel / Event workspaces receive consistent visual
  hierarchy and bilingual section framing,
- art direction uses restrained operational geometry/material depth rather than a
  generic gradient AI dashboard,
- list/detail density remains suitable for real operation,
- no change to Runtime API behavior or data ownership.

### Task 16.3 — Whole-Mission-Control browser QA ✅

Run real localhost browser visual QA for all six workspaces.

Acceptance:
- Overview, Goals, Tasks, Artifacts, Channels and Events all render bilingual
  primary UI,
- desktop hierarchy and narrow layout are coherent,
- no horizontal overflow,
- no Vite error overlay,
- browser console/runtime issues are zero,
- all existing product actions remain reachable.

Real-browser evidence is recorded in
`audits/PHASE16_MISSION_CONTROL_BILINGUAL_QA.md`.

### Checkpoint M — presentation-only bilingual visual audit ✅ PASS / ON_PLAN

Run an independent read-only OMP audit.

Audit must attack:
- frontend copy/style changes accidentally altering Runtime behavior,
- hard-coded durable state or lifecycle truth in UI,
- missing bilingual coverage on core beginner-facing flows,
- visual hierarchy regressions that hide operational controls,
- narrow-layout overflow,
- unrelated backend/Electron scope drift.

Checkpoint M is accepted only after static gates, real browser evidence and
an independent read-only OMP review are green. That acceptance is now recorded
in `audits/CHECKPOINT_M_STATUS.md`: **PASS / ON_PLAN**, no blockers.

## Phase 17 — Windows one-click launcher

Authority: `docs/WINDOWS_LAUNCHER_V1_SPEC.md`.

This slice gives the local-first Mission Control a real Windows desktop entry
point without introducing Electron or another Runtime/Watchdog authority.

### Task 17.1 — Same-origin built Mission Control serving ✅

Extend the existing FastAPI adapter so `roagent serve` can optionally mount a
pre-built `frontend/dist` after all API routes.

Acceptance:
- `/health` and all existing API routes retain precedence and behavior,
- `/` serves the built Mission Control only when explicitly configured,
- OpenAPI/generated-client contracts remain unchanged,
- Runtime Core imports no frontend or launcher concerns.

### Task 17.2 — Idempotent background launcher ✅

Add a Windows launcher that serializes startup, observes live Runtime health,
reuses a healthy Runtime, and starts one hidden Runtime only when unreachable.

Acceptance:
- no persisted PID/running boolean becomes product authority,
- foreign/unhealthy port occupancy fails closed without killing anything,
- readiness is reread after start before the browser opens,
- repeated/concurrent launcher invocation creates no duplicate Runtime,
- fatal failures are visible despite `pythonw.exe` execution.

### Task 17.3 — Watchdog-aware desktop shortcut ✅

Reuse the existing Watchdog health endpoint and silent launcher, observe Sidecar
and browser-relay dependencies, and install an actual Desktop `RoAgent.lnk`.

Acceptance:
- healthy Watchdog is reused rather than relaunched,
- unavailable Watchdog is recovered only through its existing supported silent
  launcher,
- Watchdog/Sidecar/relay degradation warns but does not block Mission Control,
- shortcut uses `pythonw.exe`, leaves no persistent console, and is idempotently
  replaceable,
- repeated shortcut clicks do not create duplicate local service processes,
- Electron remains out of scope.

### Task 17.4 — Live Windows launcher acceptance ✅

Run the real launcher and shortcut on pc2.

Acceptance:
- built Mission Control loads from the Runtime origin,
- Runtime `/health` is ready and schema-compatible,
- second launch reuses the same Runtime process,
- Watchdog process count does not increase on repeat launch,
- browser open happens after readiness,
- failure/warning paths have visible user-facing status,
- static/full-suite gates remain green.

### Checkpoint N — launcher ownership and idempotency audit ✅ PASS / ON_PLAN

Run an independent read-only OMP audit attacking duplicate process creation,
foreign-port handling, hidden second truth sources, Watchdog ownership drift,
console-window regressions, shortcut reproducibility, and Electron scope drift.

Checkpoint N is accepted after green static/full-suite gates, live Windows evidence,
and an independent read-only OMP review: **PASS / ON_PLAN**, no blockers.

## Phase 18 — Mission Control operability hardening

Authority: `docs/MISSION_CONTROL_OPERABILITY_V1_SPEC.md`.

This slice removes operator dead ends without adding a new lifecycle owner or
turning Mission Control into an Agent administration console.

### Task 18.1 — Runnable Agent recovery ✅

Expose an explicit recovery control only when Task provisioning is blocked by an
existing Agent inventory with no ACTIVE Agent.

Acceptance:
- zero-Agent first use keeps the existing Runtime bootstrap path,
- CREATED uses configure then activate,
- CONFIGURED uses activate only,
- multiple recoverable Agents require explicit selection,
- finalized-only inventory requires explicit local-Agent bootstrap,
- every attempt rereads authoritative Agent inventory,
- no Agent state is accepted or cached by the UI as truth.

### Task 18.2 — Local Runtime state hygiene ✅

Ignore `.roagent/` so Runtime SQLite/WAL/SHM files do not create false Git source
dirtiness.

Acceptance:
- no tracked file currently lives under `.roagent/`,
- WAL/SHM files are ignored,
- Runtime database behavior is unchanged.

### Task 18.3 — Real browser recovery acceptance ✅

Run a disposable schema-v3 Runtime containing exactly one CREATED Agent and one
Goal, then exercise the built Mission Control through a real Edge/CDP tab.

Acceptance:
- recovery card is visible and enabled,
- UI click is the only operator action,
- Runtime events record `agent.configured` then `agent.activated`,
- authoritative Agent state becomes ACTIVE,
- recovery card disappears after inventory refresh.

### Checkpoint O — operability ownership audit ✅ PASS / ON_PLAN

Run an independent read-only OMP audit attacking silent lifecycle mutation,
partial-failure retry behavior, arbitrary Agent selection, second-truth UI state,
Git-ignore overreach, unrelated backend/API changes, and Electron scope drift.

Checkpoint O is accepted after 8 recovery-policy/concurrency tests, full green gates,
real browser recovery evidence, and independent read-only OMP review: **PASS / ON_PLAN**.

## Phase 19 — Live execution observability and control

Authority: `docs/MISSION_CONTROL_EXECUTION_OBSERVABILITY_V1_SPEC.md`.

This slice makes the existing long-running execution operator path usable from a
single Mission Control page without changing Runtime Core or FastAPI execution
semantics.

### Task 19.1 — In-flight authoritative Task observation ✅

After Run starts, observe `GET /tasks/{task_id}` while the existing long
`POST /run` remains in flight.

Acceptance:
- RUNNING becomes visible before the provider request completes,
- inventory and selected Task use authoritative GET snapshots,
- final state is reread after the run request settles,
- the long POST response is not accepted as Task truth,
- observation failure never creates another execution path.

### Task 19.2 — Reachable and duplicate-safe Cancel ✅

Expose the existing Cancel action as soon as Runtime Core reports RUNNING and
synchronously gate duplicate Run/Cancel clicks.

Acceptance:
- Cancel is reachable during a long execution,
- duplicate operation acquisition is rejected before a React rerender,
- cancellation-request transport errors cannot regress authoritative lifecycle
  state,
- background execution observation cannot hijack another selected Task.

### Task 19.3 — Real browser execution-control acceptance ✅

Run the production-built Mission Control against a disposable schema-v3 Runtime
with a slow cancelable test adapter.

Acceptance:
- Task begins PENDING,
- browser click Run produces authoritative RUNNING while the request is still in
  flight,
- Cancel appears and is clickable in that same page,
- browser click Cancel produces CANCELLING then CANCELLED,
- worktree claim is released and the final UI projection is CANCELLED.

### Checkpoint P — execution-control ownership audit ✅ PASS / ON_PLAN

Run an independent read-only OMP audit attacking duplicate dispatch,
stale-response overwrite, selection hijack, cancellation/run-response races,
second-truth UI state, hidden backend/API drift, and accidental streaming/native
scope expansion.

Checkpoint P is accepted after 16 frontend recovery/execution concurrency tests,
full green gates, final-build browser Run/Cancel/selection-isolation evidence, and
independent read-only OMP review: **PASS / ON_PLAN**.

## Phase 20 — V1.8 proven post-dispatch execution failure

Authority: `docs/RUNTIME_V1_8_POSTDISPATCH_FAILURE_SPEC.md`.

This slice closes only post-dispatch execution failures for which the adapter can
immediately provide trusted existing `adapter.lost` evidence. UNKNOWN effects
remain conservative.

### Task 20.1 — Supervisor immediate observed-loss closure ✅

On non-timeout post-dispatch exceptions, observe the same execution once. If the
adapter proves `lost=true`, reread Task identity/state and close through existing
Runtime Core `adapter.lost -> failed` evidence.

Acceptance:
- confirmed loss produces FAILED and releases ownership,
- original execution exception is re-raised,
- unconfirmed loss or observation failure remains RUNNING,
- TimeoutError remains UNKNOWN and does not enter this path,
- concurrent cancellation wins over an in-flight loss observation.

### Task 20.2 — Codex terminal protocol-loss mapping ✅

When the Codex subprocess has exited but its terminal JSONL is unusable, mark the
registered execution as lost so Supervisor can use the existing evidence gate.

Acceptance:
- protocol failure after process exit reports `lost=true`,
- non-zero exits preserve existing loss behavior,
- execution timeout remains alive/UNKNOWN,
- cancellation-requested termination is not reclassified as loss.

### Task 20.3 — Live post-dispatch failure acceptance ✅

Run a disposable schema-v3 Runtime through the supported API/operator path with
an adapter that dispatches and then fails while proving loss.

Acceptance:
- Run request reports the provider error,
- authoritative Task projection is FAILED,
- evidence is incarnation-bound `adapter.lost`,
- active worktree claim and liveliness lease are released,
- reopening the same SQLite database reconstructs the same terminal state.

### Checkpoint Q — post-dispatch failure ownership audit ✅ PASS / ON_PLAN

Run an independent read-only OMP audit attacking accidental timeout closure,
generic-exception-as-truth, cancellation races, stale incarnation evidence,
resource/lease leaks, Codex cancellation misclassification, blind retry, and
backend/operator regressions.

Checkpoint Q is accepted after 21 focused post-dispatch/UNKNOWN/Codex tests,
195 green Python tests, full frontend/static gates, live API + Mission Control +
restart evidence, and independent read-only OMP review: **PASS / ON_PLAN**.

## Phase 21 — Durable Task outcome surface

Authority: `docs/MISSION_CONTROL_TASK_OUTCOME_V1_SPEC.md`.

This slice exposes already-durable Task results and feedback through the normal
operator surfaces without introducing a new execution or streaming path.

### Task 21.1 — Feedback projection parity ✅

Make Task feedback a consistent read-only nested resource.

Acceptance:
- missing Task raises `TaskNotFoundError`,
- existing Task with no feedback returns an empty list,
- CLI exposes `task feedback --task-id`,
- FastAPI exposes `GET /tasks/{task_id}/feedback`,
- OpenAPI/generated TypeScript client include the route and `TaskFeedbackView`,
- ordering remains Runtime Core sequence order.

### Task 21.2 — Mission Control result and feedback ✅

Render the durable Task result and ordered feedback directly in the selected
Task sheet.

Acceptance:
- result comes only from `TaskView.result`,
- feedback comes only from the read-only feedback endpoint,
- normalized payloads are visible,
- feedback uses an independent selection gate and cannot leak across Tasks,
- no feedback/result value becomes lifecycle authority.

### Task 21.3 — Restarted real-browser outcome acceptance ✅

Seed a SUCCEEDED Task through Runtime Core + Supervisor + FakeAgentAdapter, close
that execution context, serve the same SQLite database, and inspect the built
Mission Control in a real Edge tab.

Acceptance:
- SUCCEEDED state reconstructs after restart,
- durable result is visible,
- two feedback records appear in sequence with payloads,
- no active worktree remains,
- browser does not need Events/Inspector to understand the execution outcome.

### Checkpoint R — Task outcome authority audit ✅ PASS / ON_PLAN

Run an independent read-only OMP audit attacking lifecycle inference from result
or feedback, missing-Task ambiguity, feedback ordering, stale cross-selection
responses, raw provider-private data exposure, generated-client drift, and
streaming/logging scope creep.

Checkpoint R is accepted after projection/API/CLI/generated-client coverage,
16 frontend tests, 198 green Python tests, full static gates, restarted real-browser
outcome evidence, and independent read-only OMP review: **PASS / ON_PLAN**.

## Phase 22 — Durable Task evidence explanation

Authority: `docs/MISSION_CONTROL_TASK_EVIDENCE_V1_SPEC.md`.

This slice turns the Task's already-accepted terminal evidence id into a bounded,
read-only operator explanation without moving lifecycle authority out of Runtime
Core.

### Task 22.1 — Task evidence projection parity ✅

Add a Task-scoped read-only evidence projection.

Acceptance:
- Task without evidence returns null,
- missing Task raises `TaskNotFoundError`,
- bound evidence must match Task id and incarnation,
- CLI exposes `task evidence --task-id`,
- FastAPI exposes `GET /tasks/{task_id}/evidence`,
- OpenAPI/generated TypeScript client stay schema-consistent.

### Task 22.2 — Mission Control evidence explanation ✅

Render the accepted terminal evidence directly in the selected Task sheet.

Acceptance:
- evidence uses an independent selection-generation gate,
- known evidence kinds receive concise bilingual explanation,
- kind/source/time/value remain inspectable,
- evidence never becomes lifecycle truth,
- authoritative FAILED state is not replaced by a generic Run transport error.

### Task 22.3 — Real failed-Task browser acceptance ✅

Run the production-built Mission Control against a disposable Runtime whose
adapter rejects execution before an external effect and therefore produces
trusted `adapter.start_rejected` failure evidence.

Acceptance:
- browser Run click ends with authoritative FAILED,
- evidence card displays the durable rejection reason,
- generic Internal Server Error is not the primary Task conclusion,
- worktree claim is released,
- restart of the same SQLite database preserves the same evidence explanation.

### Checkpoint S — Task evidence authority audit ✅ PASS / ON_PLAN

Run an independent read-only OMP audit attacking evidence/lifecycle inversion,
wrong-task or wrong-incarnation evidence, stale cross-selection response,
provider-private leakage, generic observation-surface creep, transport-error
masking of UNKNOWN states, and generated-client drift.

Checkpoint S is accepted after Task-evidence projection/API/CLI/generated-client
coverage, 18 frontend tests, 205 green Python tests, full static gates, failed-Task
browser/restart evidence, and independent read-only OMP review: **PASS / ON_PLAN**.

## Phase 23 — Session-independent selected Task convergence

Authority: `docs/MISSION_CONTROL_TASK_CONVERGENCE_V1_SPEC.md`.

This slice keeps a selected non-terminal Task converged with Runtime Core even
when the current browser page did not originate the execution mutation.

### Task 23.1 — Bounded selected Task monitor ✅

Add a presentation-only monitor for the selected PENDING/RUNNING/CANCELLING Task.

Acceptance:
- authoritative snapshots use the existing Task generation coordinator,
- transient observation errors do not mutate lifecycle and are retried,
- each read is timeout bounded,
- terminal state stops the monitor,
- selection/effect cleanup prevents delayed commits,
- no execution is started or retried by the monitor.

### Task 23.2 — Local-operation separation ✅

Do not run the generic selected Task monitor while the current page owns an
in-flight Run or Cancel request.

Acceptance:
- Phase 19 request-aware Run/Cancel observation remains unchanged,
- a freshly opened page with no local mutation can observe an already-running
  Task,
- no second lifecycle authority or durable browser owner is introduced.

### Task 23.3 — Cross-client real-browser acceptance ✅

Use a disposable slow/cancelable Runtime and control execution only from an
external HTTP client.

Acceptance:
- selected browser Task starts PENDING,
- external Run causes the untouched page to converge to RUNNING,
- closing that page and opening a fresh page reconstructs RUNNING,
- external Cancel causes the fresh page to converge to CANCELLED,
- terminal `adapter.cancelled` evidence is displayed,
- active worktree binding disappears.

### Checkpoint T — selected Task convergence audit ✅ PASS / ON_PLAN

Run an independent read-only OMP audit attacking hidden lifecycle ownership,
duplicate local observers, stale response commits, selection leaks, polling
hangs, runaway/global polling, terminal-detail races, and WebSocket/SSE scope
creep.

Checkpoint T is accepted after 22 frontend monitor/concurrency tests, 205 green
Python tests, full static gates, cross-client fresh-page Run/Cancel evidence, and
independent read-only OMP review: **PASS / ON_PLAN**.

## Phase 24 — Runtime health convergence

Authority: `docs/MISSION_CONTROL_RUNTIME_HEALTH_V1_SPEC.md`.

This slice prevents stale browser health presentation after the Runtime daemon
stops or restarts. It is browser-only transport observation and does not become
product lifecycle authority.

### Task 24.1 — Bounded browser health monitor ✅

Replace one-shot startup health with a page-lifetime low-frequency monitor.

Acceptance:
- health reads repeat in-browser only,
- each request has a timeout and abort signal,
- failure projects Unavailable rather than stale Ready,
- recovery projects Ready without reload,
- cleanup prevents delayed commits.

### Task 24.2 — Unified health presentation ✅

Use one tri-state classifier for sidebar, topbar and Overview.

Acceptance:
- ready / unavailable / checking semantics are identical across all surfaces,
- explicit `ready:false` is Unavailable, not Checking,
- no presentation state mutates Runtime Core lifecycle.

### Task 24.3 — Real browser stop/restart acceptance ✅

Use a disposable Runtime on one local port and keep one browser page alive while
the exact Runtime listener is stopped and restarted.

Acceptance:
- live Runtime -> all health surfaces Ready,
- stopped Runtime -> all health surfaces Unavailable without page reload,
- restarted same origin -> all health surfaces Ready without page reload,
- no extra polling process or visible terminal is created.

### Checkpoint U — browser health ownership audit ✅ PASS / ON_PLAN

Run an independent read-only OMP audit attacking stale health commits, hung
requests, contradictory status surfaces, health/lifecycle inversion, hidden
Runtime restart ownership, extra process spawning, and WebSocket/SSE scope creep.

Checkpoint U is accepted after 26 frontend health/concurrency tests, 205 green
Python tests, full static gates, in-session browser Ready→Unavailable→Ready
evidence, and independent read-only OMP review: **PASS / ON_PLAN**.

## Phase 25 — Runtime reconnect rehydration

Authority: `docs/MISSION_CONTROL_RUNTIME_REHYDRATION_V1_SPEC.md`.

This slice closes the data-plane gap after Runtime transport recovery without
introducing continuous global polling or browser-owned durable state.

### Task 25.1 — Bounded inventory rehydration ✅

When browser health enters Ready, perform a short bounded authoritative inventory
refresh sequence.

Acceptance:
- transient failure retries and can succeed,
- cleanup stops future retries,
- repeated failure is bounded to three attempts,
- persistent Ready health ticks do not retrigger full inventory refresh,
- no durable object or lifecycle is inferred locally.

### Task 25.2 — Visible detail rehydration ✅

After inventory recovery succeeds, reread the currently selected Goal, Artifact
or Channel detail once.

Acceptance:
- selected Goal refreshes bound Tasks,
- selected Artifact/task-artifact view refreshes from existing read APIs,
- selected Channel refreshes topic detail,
- selected Task remains owned by the Phase 23 convergence monitor,
- Events remain explicit/manual diagnostic refresh.

### Task 25.3 — Real reconnect browser acceptance ✅

Use a disposable Runtime and keep one Goals page alive through stop/offline DB
mutation/restart cycles.

Acceptance:
- page begins with Existing Goals = 0,
- Runtime stops without page reload,
- offline CLI adds a Goal,
- same origin restarts and Existing Goals becomes 1 automatically,
- selected Goal begins with Bound Tasks = 0,
- Runtime stops again,
- offline CLI adds a Task bound to that Goal,
- same origin restarts and Bound Tasks becomes 1 automatically,
- browser performs no reload during either reconnect convergence step.

### Checkpoint V — reconnect rehydration ownership audit ✅ PASS / ON_PLAN

Run an independent read-only OMP audit attacking reconnect-trigger loops, stale
post-cleanup commits, unbounded retries, hidden continuous polling, selected
detail leaks, lifecycle inference, browser-owned cache authority, and push/runtime
restart scope creep.

Checkpoint V is accepted after 33 frontend reconnect/concurrency tests, 205 green
Python tests, full static gates, no-reload inventory/detail reconnect evidence,
and independent read-only OMP review: **PASS / ON_PLAN**.

## Phase 26 — Operator-triggered authoritative refresh

Authority: `docs/MISSION_CONTROL_OPERATOR_REFRESH_V1_SPEC.md`.

### Task 26.1 — One-shot Runtime refresh ✅

Add a topbar Refresh action that rereads authoritative inventory and the current
selected projection once, using existing generation and selection fences.

### Task 26.2 — No hidden polling regression ✅

Verify external healthy-Runtime mutations stay invisible until the operator
explicitly clicks Refresh.

### Task 26.3 — Real browser inventory/detail acceptance ✅

Verify Goals 0→1 and selected Goal Bound Tasks 0→1 only after Refresh while
Runtime remains continuously healthy.

### Checkpoint W — operator refresh ownership audit ✅ PASS / ON_PLAN

Run an independent read-only OMP audit attacking duplicate refresh, stale commit,
selection leaks, hidden polling, lifecycle inversion, and scope creep.

Checkpoint W is accepted after 36 frontend refresh/concurrency tests, 205 green
Python tests, full static gates, healthy-Runtime inventory/detail manual-refresh
evidence, and independent read-only OMP review: **PASS / ON_PLAN**.

## Phase 27 — Known worktree reuse

Authority: `docs/MISSION_CONTROL_KNOWN_WORKTREE_V1_SPEC.md`.

This slice removes repeated manual worktree-path transcription without weakening
the absolute-path and exclusive-ownership contracts from V1.6/V1.7.

### Task 27.1 — Durable known-worktree projection ✅

Expose a read-only Runtime Core projection of previously known absolute worktree
Resources.

Acceptance:
- only `kind=worktree` Resources are eligible,
- relative legacy locators are excluded,
- canonical absolute locator is returned,
- last-used ordering is durable,
- current active owner Task id is projected when present,
- no Resource/claim mutation occurs.

### Task 27.2 — CLI/API/generated client ✅

Expose the projection through `resource worktrees` and `GET /worktrees`.

Acceptance:
- CLI and API return the same Runtime-backed projection,
- generated OpenAPI/TypeScript client is current,
- no generic Resource browse/admin API is added.

### Task 27.3 — Mission Control reuse shortcut ✅

Add a Known workspaces selector above the existing editable Local workspace
field.

Acceptance:
- free historical worktree is selectable,
- actively claimed worktree is disabled and labelled in use,
- selection copies the authoritative absolute locator into the existing field,
- new/first-use paths can still be typed manually,
- optional shortcut failure does not block core provisioning,
- final provisioning still relies on Runtime Core canonicalization/claim gates.

### Task 27.4 — Real browser resource-reuse acceptance ✅

Use one released historical worktree and one actively claimed worktree.

Acceptance:
- UI disables the active candidate,
- UI enables the free candidate,
- selecting the free candidate fills its canonical path,
- provisioning succeeds,
- the new Task binding reuses the free worktree's existing `resource_id`.

### Checkpoint X — known-worktree authority audit ✅ PASS / ON_PLAN

Run an independent read-only OMP audit attacking browser path authority,
relative-locator leakage, active-owner staleness, generic Resource-surface creep,
canonical identity bypass, duplicate Resource creation, and native-filesystem
scope drift.

Checkpoint X is accepted after 5 focused Runtime/API/CLI tests, 36 frontend tests,
210 green Python tests, generated-client/static gates, real browser canonical-resource
reuse evidence, and independent read-only OMP review: **PASS / ON_PLAN**.

## Phase 28 — Read-only Workbench / Orca-sub foundation (in progress)

Authority: docs/WORKBENCH_ORCA_SUB_V0.md. This phase does NOT authorize
another Task writer or any external worker dispatch.

### Task 28.1 — Orca status observation (implemented)

GET /integrations/orca/status runs one bounded, non-mutating Orca CLI
status observation. A missing or stopped Orca runtime is an expected explicit
result, not authority to start or reset Orca.

Acceptance:
- missing/offline/running/timeout/invalid CLI responses are differentiated;
- response fields are allowlisted and never include terminal transcripts;
- the GET does not write Runtime events, tasks or resource claims;
- Python focused 5/5 and Ruff pass.

### Task 28.2 — Project/worktree/agent workbench (implemented)

Expose a Workbench navigation item reusing Runtime's already accepted known
worktree projection, Task owner IDs and Agent states, plus independent Orca status.
The UI is read-only: selection does not claim a worktree.

Acceptance:
- selected and stale/missing Task claims remain visibly occupied;
- explicit source labels prevent projecting Orca lifecycle onto Runtime;
- Orca-sub Dispatch bridge is shown as not implemented, never as ready;
- 39 frontend tests and real desktop/mobile browser acceptance pass;
- all existing Task/Goal/Artifact/Channel commands remain intact.

### Task 28.3 — Orca external Project/Worktree/Terminal inventory (implemented)

Real Orca runtime version 1.4.178-rc.2 was queried after starting its local
headless service without remote pairing. It reported 5 Projects, 6 Worktrees,
0 Terminals, and host scope local. The API and Workbench now expose separate
external source-marked projections without adopting any into Runtime claims.

Acceptance:
- bounded, allowlisted, read-only CLI queries (4s per list, max 100 objects);
- no terminal output, account data or private session payload exposed;
- timeout/partial failures remain unknown instead of falsely zero;
- 5 focused Python inventory tests and 1 Vite proxy route regression test;
- real API returns 200 JSON on /worktrees and /integrations/orca/inventory;
- Chromium Workbench selection shows Orca cs_work main + 1 child worktree;
- 390px mobile, dark-mode persistence, Task navigation remain operable;
- actual default `orca serve --no-pairing` binds 0.0.0.0:6768, so the
  temporary test process was stopped after collecting read-only evidence;
- 224/224 full Python tests, 40/40 frontend tests, Ruff, and build pass;
- six explicit Orca-sub readiness gates now include a separate unverified
  network/permission boundary before any Dispatch adapter is enabled.

### Checkpoint Y — orchestration authority audit (PENDING)

V0 and V1 read-only functionality is implemented and has passed developer tests
and browser evidence; this is **not** an independent authority audit pass.
Before any mutation/worker execution, independently audit duplicate dispatch,
host-scoped identity, stale/partial external observations, path aliases,
credential exposure, terminal retirement and Task acceptance boundaries.

No Orca Run/Task/Dispatch/Worker creation, termination or cross-host
worktree claiming is enabled. The next mutation phase needs a separate
permission policy and authoritative idempotent dispatch adapter.

## Phase 29 — Studio Chat / Orca terminal Work shell (PTY implemented; Chat in Phase 30)

Authority: docs/STUDIO_SHELL_V1.md. Supersedes the default seven-section
Mission Control UI but not the underlying Runtime commands.

- Default UI is a 2-pane Project/Worktree sidebar + Chat/Work main workspace.
- Source-marked project discovery via bounded GET /integrations/local-git and
  existing Orca inventory fallback, plus a one-prompt explicit Git repository
  registration (navigation only). No automatic claim by path/name.
- Chat now selects between API Route (default) and locally authenticated Codex,
  with real durable Conversation/Turn/ChatEvent state under a separate store.
  No implicit workspace-write Task or fake response; see Phase 30.
- Work now uses Windows pywinpty PTYs and MIT-licensed xterm.js: select
  worktree and click New Terminal (PowerShell, Codex, Claude), then type,
  switch tabs, resize, rename, split and close. No Goal/Task form is required.
  A terminal process is not a Runtime Task and cannot change Task status.
- Advanced Console retains all existing commands, reachable via shell actions.
- Original Claude-inspired warm palette preserved, responsive desktop and
  mobile Chat/Work switch with side drawer and reduced motion.

### Pending transitions

Chat provider selection is implemented; deeper custom Agent profiles and
supervised GAgent tool loops remain a separate future phase.
Terminal persistence: native PTYs are currently API-process owned; durable
survival across API restart and supervised Orca-sub Dispatch require a future
ownership/lifecycle phase. Cross-site requests and remote peers are rejected;
all terminal calls require a local ephemeral access key. No public listener.
Chat cannot implicitly start Work tasks.

## Phase 30 — BYOK-first API Route for Studio Chat (implemented locally)

Authority: docs/CHAT_API_ROUTING_V1.md. User priority is cost-efficient
API Key + route, with Codex ChatGPT login as an optional separate provider.

- Expose settings for API Base URL, Responses vs Chat Completions,
  model ID and Windows DPAPI-protected per-user API Key.
- Support environment key fallback and a custom HTTPS model gateway.
  Local-only HTTP is allowed for an explicitly selected loopback service.
- Deny credential-bearing URLs and bearer-token redirects; never store keys
  in Chat SQLite, frontend assets, Git or model request payload JSON.
- Stream either protocol into the durable Chat event log. Bound restored
  conversation context to avoid silently sending megabytes of paid history.
- Keep Codex CLI login unchanged; do not introduce redundant OAuth
  credentials in the route-first path.
- Frontend routes directly to the selected provider and persists route
  metadata; empty configurations cannot silently start model requests.
- A synthetic local HTTP router was used through the real Chromium UI:
  route/protocol/model/key saved, a Chat Turn streamed a real local response,
  refresh restored the answer, and Runtime Task events were unchanged.
  Test Key was removed. No third-party paid inference was initiated.
- Python and front-end full suites, routing security tests and CDP
  replay should remain green before shipping.

### Pending Phase 30 acceptance

A real user-owned external provider Key/model must successfully complete one
authorized inference before marking that particular gateway compatible.
Gateway pricing/entitlement cannot be inferred from a saved API Key.
Persistent multi-profile API routing is deferred pending real user demand.
