# Robotics / Communications → Agent Runtime Transfer Map — Foundation V0

## Thesis

Do not copy robotics vocabulary cosmetically.

Transfer the protocol structures that exist because robots must survive partial failure, timing uncertainty, stale state, competing controllers and lossy communication.

The target Agent Runtime should treat:

- an Agent as a **managed execution node**,
- a Task as a **long-running Action**,
- runtime state as **authoritative control state**,
- messages as typed communication contracts,
- process/tool outputs as **observations** rather than truth,
- permissions and workspaces as **claimed resources**,
- liveness as a **lease/deadman condition**,
- recovery as an explicit **failsafe transition**.

---

## A. Communication primitives

### 1. ROS 2 Topic → Agent Topic / Event Channel

**Robotics idea**
Anonymous typed pub/sub for continuous or asynchronous data.

**Replace in current Agent systems**
Hard-coded sender→recipient chat routing and arbitrary broadcast messages.

**Agent primitive**
`Topic<T>` with publishers/subscribers and explicit channel policy.

Examples:
- `findings`
- `patches`
- `review.verdict`
- `runtime.health`

**V1:** YES.

---

### 2. ROS 2 Service → Agent Service / Query

**Robotics idea**
Short request/response interaction with a prompt result.

**Replace**
Using a long-running worker or chat exchange for simple queries.

**Agent primitive**
`Service<Request, Response>`.

Examples:
- inspect current git HEAD
- ask current capability set
- resolve a configuration value
- get an artifact pointer

**V1:** YES, but can initially be represented by ordinary runtime RPC.

---

### 3. ROS 2 Action → Task execution

**Robotics idea**
Goal → accepted/rejected → feedback → result, with cancellation.

**Replace**
“Send prompt, poll until agent says done”.

**Agent primitive**
`Action<Goal, Feedback, Result>`.

Required semantics:
- stable action/task id
- accept/reject
- progress/feedback stream
- cancel request
- terminal result: succeeded / failed / cancelled
- process exit is NOT equivalent to task completion

**V1:** MUST HAVE.

---

### 4. DDS / ROS 2 QoS → Channel Policy

**Robotics idea**
Reliability, durability, history, depth, deadline, lifespan and liveliness are explicit per-channel behavior.

**Replace**
One universal message queue with undocumented assumptions.

**Agent primitive**
`ChannelPolicy`:

- reliability: best_effort | reliable
- durability: volatile | retained
- history: keep_last | keep_all
- depth
- deadline
- lifespan / TTL
- liveliness lease
- priority

Examples:
- token-stream: best effort, shallow queue
- task-result: reliable, retained
- health: short TTL, deadline
- decision request: reliable, retained until answered

**V1:** reliability + retention + deadline/TTL; expand later.

---

### 5. MAVLink Command + COMMAND_ACK → Runtime Command Receipt

**Robotics idea**
A command has identity, acknowledgement, progress/result and retry semantics.

**Replace**
Blindly re-sending a tool/runtime command after timeout.

**Agent primitive**
Every side-effecting command gets:
- `command_id`
- accepted/rejected receipt
- optional in-progress receipt
- terminal result
- idempotency/replay contract

Timeout means UNKNOWN, not failed.

**V1:** MUST HAVE.

---

### 6. MAVLink / PX4 proof-of-life → Agent Liveliness Lease

**Robotics idea**
Offboard control is valid only while the external controller continuously proves liveness; loss triggers failsafe.

**Replace**
“Agent was alive 30 seconds ago so it probably still owns this task.”

**Agent primitive**
Authority lease:
- holder identity
- lease expiry
- heartbeat deadline
- renewal
- automatic revocation/failsafe on loss

**V1:** MUST HAVE.

---

### 7. Zenoh key expressions + pub/sub/query → Remote Agent Fabric

**Robotics idea**
One fabric can support pub/sub, query/reply, liveliness, storage and hierarchical keys.

**Replace**
Separate ad-hoc remote message, state and discovery paths.

**Agent primitive**
Transport abstraction capable of local DB-backed operation first, then remote fabric.

Potential addressing:
- `workspace/<id>/task/<id>/feedback`
- `agent/<id>/health`
- `topic/findings/**`

**V1:** NO. Define an interface only. Consider Zenoh in remote/server phase.

---

## B. Lifecycle and authority

### 8. ROS 2 Managed Node Lifecycle → Agent Lifecycle

**Robotics idea**
A node exposes a standard lifecycle to an external supervisor.

**Replace**
Agent state inferred from subprocess presence, last message or UI spinner.

**Agent primitive**
Suggested external lifecycle:

`created → configured → ready → active → stopping → finalized`

with explicit error/recovery transitions.

Keep transition state separate from steady state.

**Invariant**
Only Runtime Core accepts lifecycle transitions.

**V1:** MUST HAVE.

---

### 9. PX4 Commander / flight modes → Supervisor State Machine

**Robotics idea**
One commander owns mode transition and failsafe decisions.

**Replace**
Multiple components (UI, watchdog, agent process, coordinator) independently deciding what “running/stopped/recovered” means.

**Agent primitive**
One supervisor authority owns:
- mode/lifecycle transition
- failsafe policy
- recovery policy
- human override

**V1:** MUST HAVE.

---

### 10. ros2_control Resource Manager → Resource Claims

**Robotics idea**
Controllers claim command/state interfaces; conflicting access is rejected.

**Replace**
Two agents silently owning the same worktree, browser session, file scope or terminal.

**Agent primitive**
`ResourceClaim`:
- resource id
- owner
- exclusive/shared mode
- lease
- generation
- revocation

Resources may include:
- worktree
- repository mutation lane
- terminal
- browser session
- file subtree
- GPU/model slot
- external account/action capability

**V1:** worktree + execution-session claims.

---

### 11. Control authority / arbitration → Human and agent priority

**Robotics idea**
Only the current controller has authority; manual/safety override may preempt autonomous control.

**Replace**
Ambiguous “who gets to decide now?” behavior.

**Agent primitive**
Explicit control authority hierarchy:
1. safety/runtime governor
2. human operator
3. coordinator
4. worker

Preemption is a state transition, not merely another message.

**V1:** MUST HAVE.

---

## C. Execution and scheduling

### 12. ROS 2 Executor → Runtime Executor

**Robotics idea**
Executor schedules callbacks for subscriptions, services, timers and actions.

**Replace**
Every incoming event spawning uncontrolled async work.

**Agent primitive**
Executor with bounded concurrency and explicit runnable queues.

**V1:** MUST HAVE.

---

### 13. Callback Groups → Concurrency Domains

**Robotics idea**
Mutually-exclusive vs reentrant callback groups constrain concurrency.

**Replace**
Per-module mutex hacks and accidental concurrent state mutation.

**Agent primitive**
Concurrency groups:
- exclusive: lifecycle/persistence/resource mutation
- reentrant: pure reads, independent observations
- bounded: tool/model requests

**V1:** YES.

---

### 14. Real-time scheduling / deadlines → Deadline-aware runtime

**Robotics idea**
Deadline misses are part of correctness, not just “slow”.

**Replace**
Unbounded waits and ambiguous timeouts.

**Agent primitive**
Every long operation can declare:
- execution timeout
- response deadline
- freshness deadline
- cancellation grace period

**V1:** YES.

---

### 15. Open-RMF task bidding → Agent Selection

**Robotics idea**
Fleets bid on tasks using cost/capability, and a dispatcher awards the task.

**Replace**
Coordinator hard-codes which agent to use.

**Agent primitive**
Agents advertise:
- capabilities
- current load
- model/tool availability
- cost / expected duration
- affinity / resource locality

Dispatcher requests bids and chooses by policy.

**V1:** NO. Start with deterministic explicit selection. V2.

---

## D. Planning and supervisory behavior

### 16. Behavior Trees → Supervisory workflow policy

**Robotics idea**
Reactive, inspectable control composition with Sequence / Fallback / Parallel / Decorator nodes.

**Replace**
Workflow logic encoded only in natural-language coordinator prompts.

**Agent primitive**
Behavior-tree-like supervisory policy for:
- retry
- fallback
- parallel evidence gathering
- human approval
- cleanup

Do not use it as the persistence model.

**V1:** NO. Build runtime primitives first; add V2 policy layer.

---

### 17. Hierarchical Control → Goal / Planner / Executor separation

**Robotics idea**
High-level planner does not directly drive actuators; lower layers own execution and stabilization.

**Replace**
One “super agent” planning, executing, observing and recovering everything.

**Agent layers**
- Goal layer: user intent / acceptance criteria
- Planner layer: decomposition / allocation
- Runtime layer: lifecycle, messaging, resources
- Adapter layer: concrete agent/tool process
- Observation layer: actual external state

**V1:** architectural invariant.

---

### 18. MPC / Receding Horizon → Replanning

**Robotics idea**
Plan a finite horizon, execute a small portion, re-estimate state, replan.

**Replace**
Generating a giant task plan once and assuming reality remains unchanged.

**Agent primitive**
Plan only the next bounded frontier; after meaningful observations, recompute.

**V1:** process principle, not kernel feature.

---

## E. State, observability and failure

### 19. State Estimation → Observed / Reported / Inferred facts

**Robotics idea**
Measurements are observations; the estimated system state is a separately maintained belief.

**Replace**
Treating an agent’s text claim as authoritative world state.

**Agent primitive**
Each fact has:
- value
- source
- observed_at
- freshness
- confidence / authority class

Distinguish:
- observed: file/git/process/API evidence
- reported: agent says X
- inferred: runtime derives X

**V1:** MUST HAVE for transparency.

---

### 20. FDIR (Fault Detection, Isolation, Recovery) → Failure taxonomy

**Robotics idea**
Detect fault, isolate component, execute recovery; do not collapse all faults into one “error”.

**Replace**
Generic retry.

**Agent failure classes**
- process lost
- liveness lost
- delivery uncertain
- tool failure
- invalid transition
- resource conflict
- deadline miss
- permission denied
- result validation failure

Each class has a distinct recovery policy.

**V1:** MUST HAVE.

---

### 21. Failsafe / fallback controller → Recovery policy

**Robotics idea**
Loss of primary controller causes a known safe fallback.

**Replace**
Watchdog guessing what prompt to send after something goes silent.

**Agent primitive**
Per-task/runtime fallback:
- pause
- revoke authority
- restart same adapter
- reassign
- require human
- finalize failed

**V1:** MUST HAVE, initially conservative.

---

### 22. Flight data recorder / black box → Event ledger

**Robotics idea**
Reconstruct what happened from timestamped authoritative events.

**Replace**
Debugging from chat transcript and scattered logs.

**Agent primitive**
Append-only event ledger with:
- event id
- command id
- causation id
- correlation id
- source identity
- timestamp
- old/new state
- receipt/result

Materialized current state is a projection.

**V1:** MUST HAVE.

---

### 23. Hardware-in-the-loop / simulation → Agent Runtime Simulation

**Robotics idea**
Exercise controller logic without risking real hardware.

**Replace**
Testing orchestration only against real model/API/tool side effects.

**Agent primitive**
Fake adapters and deterministic event scripts that emulate:
- delayed agent
- failed tool
- dropped message
- crash
- stale heartbeat
- conflicting resource claim

**V1:** basic fake adapters YES; full simulator later.

---

### 24. Reference Governor / Safety Filter → Command Admission

**Robotics idea**
A desired command is not applied unless it is admissible under constraints.

**Replace**
Prompting an agent “don’t touch X” and hoping it complies.

**Agent primitive**
Before side effects:
`intent → admission policy → authorized command → effect`

Constraints:
- filesystem scope
- network/tool capability
- destructive-operation approval
- rate / budget
- environment boundary

**V1:** core architecture; start with workspace/tool capabilities.

---

## Minimal protocol kernel proposed for V1

Do not implement all 24 concepts.

The minimum kernel should expose only these first-class primitives:

1. **ManagedNode / Agent**
2. **Action / Task**
3. **Topic / Channel**
4. **Command + Receipt**
5. **Lease / Liveliness**
6. **Resource + Claim**
7. **Observation / Fact**
8. **Event**
9. **Supervisor**

Everything else should compose from these or remain a future policy layer.

## Core composition invariant

> There must be only one independently effective owner for lifecycle, control authority and durable execution state.

UI, FastAPI, adapters, watchdogs and agents may request or observe transitions.
They may not independently decide that a transition happened.

## Sources / study targets

- ROS 2 interfaces: https://github.com/ros2/ros2_documentation
- ROS 2 lifecycle design: https://design.ros2.org/articles/node_lifecycle.html
- ros2_control: https://control.ros.org/
- BehaviorTree.CPP: https://github.com/BehaviorTree/BehaviorTree.CPP
- Open-RMF demos/task dispatch: https://github.com/open-rmf/rmf_demos
- PX4 commander/offboard/failsafe: https://github.com/PX4/PX4-Autopilot
- MAVLink microservices/command protocol: https://mavlink.io/
- Eclipse Zenoh: https://github.com/eclipse-zenoh/zenoh
