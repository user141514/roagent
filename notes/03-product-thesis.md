# Product Thesis — Foundation V0

## One-sentence product

A **local-first, robotics-inspired control plane and runtime for developing, running and debugging software agents**, with explicit lifecycle, communication contracts, resource ownership, durable state and recoverable execution.

## What this product is NOT

It is not primarily:
- another chat app,
- another coding model,
- another prompt framework,
- another visual DAG builder,
- another terminal multiplexer,
- another all-in-one IDE.

Those can be surfaces or adapters.

The product is the **runtime/control system underneath them** plus a human-friendly mission-control UI.

## Target user

Primary:
- developers building or operating multiple software agents,
- coding/research-agent power users,
- teams that need agent behavior to be inspectable and recoverable.

MVP wedge:
- local coding/research agents launched as subprocesses.

Long-term scope:
- any local or remote agent adapter that can implement the runtime contract.

## Jobs to be done

### JTBD 1 — Start

> I give the system a goal and a repository/workspace; it starts the right agent execution without making me learn its internal process model.

### JTBD 2 — Understand

> At any time I can answer: what is running, what owns what, what is it doing, what is it waiting for, and what evidence supports that state?

### JTBD 3 — Control

> I can pause, cancel, override, reassign or recover work through explicit commands with receipts.

### JTBD 4 — Collaborate

> Agents communicate through declared contracts rather than hard-coded prompt-to-agent wiring.

### JTBD 5 — Recover

> A crash, timeout or lost connection produces a known state and recovery path, not an ambiguous “maybe still running” situation.

### JTBD 6 — Reconstruct

> I can replay the event history and understand why the runtime reached its current state.

## Problem statement

Current agent tooling frequently conflates five different things:

1. user intent,
2. orchestration policy,
3. message transport,
4. process lifecycle,
5. UI/chat state.

This creates opaque systems where:
- prompts become control protocols,
- a process existing is mistaken for work progressing,
- agent claims are mistaken for external facts,
- retries can duplicate side effects,
- multiple components can think they own the same state,
- failures become “send another prompt”,
- the user must learn internal runtime concepts to use the product.

The product exists to separate those concerns.

## User-visible promise

### Simple outside

A new user should need to understand only:

1. **Goal** — what should happen?
2. **Agent** — who can work?
3. **Task** — what unit of work exists?
4. **Channel** — what information flows?
5. **Artifact** — what durable output was produced?

### Rigorous inside

Internally, the runtime may maintain:
- dispatches,
- leases,
- claims,
- receipts,
- process incarnations,
- projections,
- event generations,
- transport details.

Those are diagnostic concepts, not mandatory onboarding concepts.

## Product principles

### P1. User manages goals; runtime manages agents.

The UI should not make “open terminal / spawn process / choose worktree / send watchdog prompt” the default workflow.

### P2. Control state is explicit.

No important lifecycle state is inferred from a spinner or text message.

### P3. Agent output is an observation, not truth.

Runtime facts keep provenance.

### P4. Commands have receipts.

Side effects have stable identity and known retry semantics.

### P5. Every authority has an owner and a lease.

No ambiguous concurrent ownership.

### P6. Communication is typed by purpose.

Use Topic / Service / Action semantics instead of one universal chat message.

### P7. Failure is a state transition.

Timeout, crash, cancellation and lost liveness are explicit outcomes/conditions.

### P8. The event ledger is the black box.

Current state must be reconstructible.

### P9. FastAPI and UI are adapters.

They never become an independent state owner.

### P10. Local first, remote later.

Do not pay distributed-systems complexity before local semantics are correct.

## System outcome

A developer can launch and supervise multiple agents with a simple interface while the runtime guarantees that lifecycle, authority, messaging and recovery remain inspectable and single-owned.

## Core composition model

```text
User / UI / CLI
      |
      v
Command API (FastAPI adapter)
      |
      v
Runtime Core  <---- policy / planner
      |
      +---- transactional state + event ledger
      |
      +---- durable effect/outbox
      |
      v
Supervisor / Executor
      |
      +---- Agent adapters
      +---- Tool adapters
      +---- Resource adapters
      |
      v
External world
      |
      v
Observations
      |
      +----> Runtime Core
```

## Strong invariant

> FastAPI, UI, agent adapters and watchdogs may request or observe state transitions; only Runtime Core can accept them as authoritative runtime state.

## Counterexample this prevents

Bad composition:

- agent says “done”
- UI marks Task completed
- process is still writing files
- watchdog sees process alive and sends another prompt
- coordinator reassigns the same work

Every component can look locally reasonable while the overall state is contradictory.

Correct composition:

- agent’s “done” is a reported observation
- Runtime Core validates completion criteria
- Runtime Core commits the terminal transition
- resource claims are released transactionally
- UI and watchdog observe the same committed state

## Initial success criteria

A V1 deserves to exist only if it can demonstrate:

1. A new developer can get one agent task running in <= 5 minutes.
2. Every Task has a deterministic lifecycle and terminal result.
3. Killing an agent process produces an explicit lost/failsafe state.
4. Repeating a command with the same command id cannot duplicate the effect.
5. Two agents cannot simultaneously own an exclusive worktree/resource claim.
6. Topic routing can deliver to declared subscribers without new message-lifecycle state.
7. Restarting the runtime reconstructs current state from durable storage.
8. The UI can explain every displayed state with underlying runtime evidence.

## Non-goals for first implementation

- hosted multi-tenant service
- marketplace
- visual workflow DSL
- autonomous bidding scheduler
- general remote mesh
- distributed consensus
- model training
- browser/IDE replacement
- “fully autonomous company” product claims
