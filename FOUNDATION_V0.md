# Agent Product Foundation V0

Status: pre-implementation foundation complete through Step 4.5.

## Step 1 — Frontend references

Done.

Five shallow reference repositories are cloned under `references/frontend/`:

- shadcn-ui/ui
- assistant-ui/assistant-ui
- assistant-ui/tool-ui
- vercel/chatbot
- refinedev/refine

See `notes/01-frontend-reference-map.md`.

## Step 2 — Robotics / communications transfer map

Done.

The product will not copy robotics terminology blindly.
It will transfer proven protocol structures around:

- lifecycle
- Topic / Service / Action
- QoS
- command acknowledgement
- liveliness leases
- supervisor/failsafe
- resource claims
- arbitration
- executors/concurrency groups
- state estimation/provenance
- fault isolation/recovery
- event recorder
- simulation
- behavior trees
- bidding/allocation
- receding-horizon planning

See `notes/02-robotics-to-agent-transfer-map.md`.

## Step 3 — Product service purpose

Done.

Product thesis:

> A local-first, robotics-inspired control plane and runtime for developing, running and debugging software agents, with explicit lifecycle, communication contracts, resource ownership, durable state and recoverable execution.

MVP wedge: local coding/research agents.

The beginner-facing model is intentionally only:

- Goal
- Agent
- Task
- Channel
- Artifact

See `notes/03-product-thesis.md`.

## Step 4 — Product forms

Done.

Recommended start:

> Local runtime daemon + CLI + browser Mission Control.

Desktop packaging, server mode, SDK, workflow canvas and IDE adapters are later surfaces around the same kernel.

## Step 4.5 — Candidate stack

Done.

Recommended V1:

- Python 3.13+
- FastAPI as transport adapter, not state owner
- Pydantic v2
- AnyIO/asyncio
- SQLite WAL
- SQLAlchemy Core/Alembic or small explicit SQL layer
- React 19 + TypeScript + Vite
- shadcn/ui/Radix
- TanStack Query
- optional Zustand for local UI only
- WebSocket for live projections
- pytest + Hypothesis + Playwright

Do not introduce Redis/NATS/Zenoh or a Rust sidecar until a measured need exists.

See `notes/04-product-forms-and-stack.md`.

## Architecture gate before Step 5

### System outcome

A developer can operate several agents through a simple UI while lifecycle, authority, durable state and recovery remain explicit and reconstructible.

### Single-owner invariant

> Runtime Core is the only acceptance authority for lifecycle, resource ownership and durable task state.

FastAPI, UI, agents and watchdogs are adapters/observers/requesters.

### Next step

Step 5 should begin with the runtime kernel, not FastAPI routes and not polished UI.

First vertical proof:

```text
create agent
→ configure
→ activate
→ create Action task
→ claim worktree
→ run fake adapter
→ receive feedback
→ complete
→ restart runtime
→ reconstruct identical terminal state
```

Then test:

- process crash
- liveness expiry
- duplicate command id
- resource conflict
- cancellation

Only after this kernel is green should real agent adapters and rich UI be added.
