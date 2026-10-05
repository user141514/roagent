# Product Forms and Candidate Stack — Foundation V0

## Product forms

These forms are not mutually exclusive; they are packaging layers around the same runtime.

| Form | What the user sees | Strength | Weakness | Recommendation |
|---|---|---|---|---|
| Local Runtime + Web Mission Control | browser UI backed by localhost daemon | fastest iteration, clean separation, easiest debugging | not a native-app feel initially | **Start here** |
| Desktop Mission Control | Tauri/Electron wrapper around same runtime | easy onboarding, tray/background, native shortcuts | packaging/process complexity | Phase 2 |
| CLI / TUI | commands + structured status | scriptable, transparent, excellent recovery path | poor discoverability for beginners | Ship alongside V1 |
| SDK / Embedded Runtime | library inside another app | lets others build products on top | API stability burden | After kernel settles |
| Headless Server | remote control plane | teams, CI, remote workers | auth/distributed complexity | Later |
| Visual Workflow Builder | graph/canvas | approachable for complex composition | easily becomes product before runtime is correct | Later policy layer |
| IDE Extension | VS Code/JetBrains surface | close to developer workflow | inherits host limitations, hides runtime | Adapter, not core product |

## Recommended product shape

### V0/V1

```text
Local daemon
  + CLI
  + Browser Mission Control
```

The browser is just the first UI.
The daemon remains usable without it.

### V2

Package the same web frontend and daemon into a desktop shell.

### Why not start with another IDE

The differentiator is not an editor.

The differentiator is:
- explicit lifecycle,
- reliable orchestration protocol,
- resource ownership,
- event history,
- recoverability,
- transparent state.

An IDE shell can be added later without changing the kernel.

---

# Candidate technology stacks

## Stack A — Python Runtime + FastAPI + React

### Backend
- Python 3.13+
- FastAPI
- Pydantic v2
- AnyIO / asyncio
- SQLite WAL
- SQLAlchemy Core + Alembic, or a deliberately small direct-SQL repository layer
- structlog
- uv

### Frontend
- React 19
- TypeScript
- Vite
- shadcn/ui + Radix primitives
- Tailwind/CSS variables
- TanStack Query for server state
- Zustand only for local UI state
- React Flow for optional topology/task graph
- xterm.js only for terminal drill-down
- assistant-ui/tool-ui patterns for conversation/tool surfaces

### Tests
- pytest
- Hypothesis for lifecycle/state-machine properties
- crash/restart integration tests
- Playwright for UI
- fake agent adapters for deterministic fault tests

### Advantages
- fastest route to working semantics
- FastAPI aligns naturally with later UI/API work
- easy to inspect and modify
- strong ecosystem for AI adapters

### Risks
- cross-platform process supervision can become awkward
- Python type/runtime boundaries are less strict than Rust
- CPU-heavy workloads should not live in the control plane

### Verdict
**Recommended for V1.**

The product differentiator is protocol semantics, not runtime throughput.

---

## Stack B — Rust Runtime + Axum + React/Tauri

### Backend
- Rust
- Tokio
- Axum
- SQLx + SQLite
- tracing
- optional Zenoh later

### Frontend
- React/TypeScript or Svelte
- Tauri desktop shell

### Advantages
- strongest lifecycle/resource/process control
- excellent cross-platform daemon
- natural fit for leases, supervisors and deterministic state
- easy eventual native packaging

### Risks
- slower product iteration
- agent/provider ecosystem remains Python-heavy
- more engineering before first useful product

### Verdict
Strong V2 kernel candidate, not first implementation unless Python process supervision proves inadequate.

---

## Stack C — Python Domain Core + Rust Supervisor Sidecar

### Design
- Python owns domain protocol and API
- Rust owns process lifecycle / PTY / OS-specific resource supervision

### Advantages
- good long-term division of responsibilities

### Risks
- two-process architecture introduces exactly the ownership/synchronization complexity the project is trying to avoid
- premature before requirements are stable

### Verdict
Do not start here. Introduce only if evidence forces it.

---

# Recommended V1 stack

## Runtime boundary

**FastAPI is NOT the runtime.**

Use this package separation:

```text
backend/
  runtime_core/
    domain/
    commands/
    lifecycle/
    messaging/
    resources/
    policies/
    projections/

  persistence/
    schema/
    repositories/
    migrations/

  supervisor/
    process/
    adapters/
    observations/

  api/
    fastapi_app/
    routes/
    websocket/

frontend/
  src/
    app/
    features/
    components/
    runtime-client/
```

`runtime_core` must have no FastAPI dependency.

## Persistence model

Start with SQLite in WAL mode.

Authoritative durable primitives:

- commands
- command_receipts
- events
- agents
- tasks/actions
- resource_claims
- channels/topic policies
- deliveries
- artifacts
- observations

Recommended rule:

> current state tables are materialized operational state; the event ledger records why transitions happened.

Do not make arbitrary UI caches authoritative.

## Transaction pattern

For every side-effecting command:

```text
receive command
→ validate preconditions
→ allocate command_id / check idempotency
→ transactionally commit intended state + outbox event
→ supervisor executes external effect
→ observe effect
→ transactionally commit observed result
→ publish projection update
```

A timeout between external effect and observation becomes UNKNOWN and is reconciled, not blindly retried.

## API

### Commands
REST/JSON is sufficient initially.

Examples:
- `POST /tasks`
- `POST /tasks/{id}/cancel`
- `POST /agents/{id}/activate`
- `POST /topics/{topic}/publish`

### Read model
REST for snapshots.

### Live state
WebSocket for events/projection updates.

Do not use WebSocket messages themselves as durable truth.

## Contract generation

- Pydantic models define wire schema.
- Generate TypeScript API types from OpenAPI.
- Do not hand-maintain Python and TS versions independently.

## Agent adapter interface

Minimum adapter contract:

```python
class AgentAdapter:
    async def configure(...)
    async def start(...)
    async def send(...)
    async def cancel(...)
    async def stop(...)
    async def observe(...)
```

Initial adapters:
1. Codex CLI
2. Claude Code
3. OpenCode
4. Generic subprocess

Provider-specific state does not leak into Runtime Core.

## OS/process supervision

V1:
- subprocess/process-group abstraction
- monotonic heartbeat timestamps
- stable process incarnation id
- bounded stop → terminate → kill sequence
- never identify a process by PID alone after restart

Windows Job Objects / native helper can be introduced behind `ProcessSupervisor` if tests demonstrate a real gap.

## Messaging

Do not deploy Redis/NATS/Zenoh in V1.

Use:
- SQLite-backed durable deliveries for reliable messages
- in-process notification/wakeup
- WebSocket only as UI projection transport

Define a `Transport` interface now so remote transport can be added later.

## UI state split

- TanStack Query: runtime/server snapshots
- WebSocket event stream: invalidate/update projections
- Zustand: purely local state such as selected tab, layout, panels
- Never duplicate lifecycle truth in a frontend store

## Frontend initial information architecture

Recommended first shell:

```text
LEFT
  Goals / Tasks / Agents

CENTER
  selected Task timeline
  messages / tool events / artifacts

RIGHT
  authoritative state inspector
  lifecycle
  resource claims
  liveness
  current command/receipt
  evidence/provenance

BOTTOM / optional
  terminal / raw logs
```

Beginner mode hides the right/bottom diagnostics until requested.

## First implementation rule

Before any polished UI, prove these runtime properties with tests:

1. lifecycle transition legality
2. command idempotency
3. crash/liveness loss
4. resource-claim conflict
5. restart recovery
6. Action cancel/result semantics
7. Topic delivery without duplicate lifecycle ownership

Only after those pass should the frontend become more than a basic inspector.
