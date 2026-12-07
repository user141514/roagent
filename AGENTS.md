# RoAgent Engineering Contract

## Product authority

- `FOUNDATION_V0.md` defines the product thesis through Step 4.5.
- `docs/RUNTIME_V1_SPEC.md` is the authoritative Step 5 runtime contract.
- `docs/IMPLEMENTATION_PLAN.md` defines the current implementation order.
- Reference repositories under `references/frontend/` are read-only study material and are not part of product source.

## Current Chat entry

Read `docs/API_CHAT_V1_20261017.md` before changing Chat. The user-facing entry is one API-driven Chat with workspace selection and an explicit Sub toggle. Do not restore multiple engine pickers or treat saved credentials as verified inference. Historical provider records remain readable; new UI sends use `api_agent` and the RoAgent-owned tool loop.

## Core invariant

> Runtime Core is the only acceptance authority for lifecycle, resource ownership, command effects, and durable Task state.

UI, FastAPI, agent adapters, watchdogs and external processes may request or observe transitions. They must never independently make a transition authoritative.

## Engineering rules

1. Build the runtime kernel before polished UI.
2. Use thin vertical slices and TDD.
3. Every side-effecting command has a stable command id and explicit replay/idempotency semantics.
4. Timeout/transport loss means UNKNOWN unless the runtime can prove the external effect did not happen.
5. PID/process existence is never sufficient identity. Use stable logical id plus process incarnation.
6. Agent text is `reported` evidence, not authoritative external fact.
7. Exclusive resource claims must be accepted transactionally by Runtime Core.
8. Current-state projections may be rebuilt; the event ledger records why transitions happened.
9. FastAPI is an adapter only. `runtime_core` must not import FastAPI.
10. Do not add Redis, NATS, Zenoh, Rust sidecars, a workflow DSL, or a distributed coordinator without evidence that the local kernel requires them.

For Settings/UX work, read `docs/SETTINGS_CENTER_REDESIGN_20261016.md` first. Keep detailed lifecycle, authentication and API behavior in this agent-facing document, not the ordinary Settings screen. Only show controls, clear states, real errors, and necessary confirmations.

For the read-only observation console, `docs/OBSERVATION_CONSOLE_V1_20261016.md` supersedes the previous seven-section Advanced Console UI. The only visible sections are Timeline, Facts, and event-based Graph. Studio owns user execution; observer queries cannot issue commands, forge evidence, or treat Chat replies/terminal existence as Runtime Task completion.

## Mandatory audit checkpoints

At each checkpoint in `docs/IMPLEMENTATION_PLAN.md`, launch an independent Orca reviewer in read-only mode.

Every audit must answer:

### A. Code / architecture audit
- Is there a second independently effective truth source?
- Can illegal lifecycle transitions be committed?
- Can one command execute twice after timeout/retry?
- Can two owners hold an exclusive resource?
- Can process identity be confused after restart?
- Can an adapter or UI bypass Runtime Core?

### B. Plan-drift audit
- What current work is not required by `FOUNDATION_V0.md` or `docs/RUNTIME_V1_SPEC.md`?
- Has a future V2 concept leaked into V1?
- Is the current slice still the smallest testable path to the stated user capability?
- What should be deleted or deferred now?

Audit findings are evidence, not authority. Runtime design changes must be reflected in the spec before implementation continues.

## First completion target

The first runtime vertical slice is complete only when all of this is proven:

```text
create Agent
-> configure Agent
-> activate Agent
-> create Action Task
-> claim an exclusive worktree Resource
-> execute through FakeAgentAdapter
-> persist feedback/result/events
-> complete Task
-> reopen Runtime Core from the same SQLite database
-> reconstruct the same authoritative terminal state
```

Then prove:
- duplicate command id is replay-safe,
- conflicting exclusive claim is rejected,
- invalid lifecycle transition is rejected.

Do not begin FastAPI or rich frontend work before this checkpoint passes and an Orca audit has reviewed it.
