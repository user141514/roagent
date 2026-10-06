# V1.7 Task Provisioning Operator Smoke

## Scope

Live localhost browser verification for the beginner-facing runnable Task flow on
`feat/task-provisioning-v1`.

The browser used the production generated Runtime client against FastAPI backed
by Runtime Core. Execution used `FakeAgentAdapter` so the full Supervisor path
could reach a deterministic terminal state without external Codex effects.

## Flow A — first use → provision → abandon

Initial durable state:

- two Goals,
- zero Agents,
- zero Tasks.

Observed browser state before provisioning:

```text
bilingual Task surface: true
advanced Agent chooser: absent
runtime assignment:
  Agent 由运行时确定 / Agent selected by Runtime
  首次使用会自动建立本地 Agent / First use bootstraps a local Agent
```

After submitting Goal + Task instruction + absolute local workspace:

```text
Task state: 待执行 / Pending
actions:
  运行 / Run
  放弃 / Abandon
worktree binding:
  authoritative locator
  resource_id
  claim_id
```

Runtime created exactly one `Local Agent` and left it ACTIVE.

After pressing `放弃 / Abandon`:

```text
Task state: 已取消 / Cancelled
active Task actions: none
active worktree binding: none
```

Runtime event evidence included:

- `resource.claim.released`
- `task.cancelled`
- reason `abandoned_before_execution`

No AgentAdapter cancellation was involved.

## Flow B — one ACTIVE Agent → provision → run

The existing ACTIVE `Local Agent` was reused.

Normal form state:

```text
advanced Agent chooser: absent
runtime assignment:
  Agent 由运行时确定 / Agent selected by Runtime
  Local Agent · ACTIVE
```

After provisioning:

```text
Task state: 待执行 / Pending
actions:
  运行 / Run
  放弃 / Abandon
authoritative active worktree binding: present
```

After `运行 / Run` through Supervisor + FakeAgentAdapter:

```text
Task state: 已完成 / Succeeded
result:
  ok = true
  summary = fake adapter completed
active worktree binding: none
message:
  执行请求已完成 / Run completed
```

Runtime terminal evidence included `task.succeeded` with an accepted observation
id.

## Agent ambiguity UI

A second ACTIVE Agent was added only in the disposable smoke database.

Mission Control then showed:

- `高级：选择 Agent / Advanced: select Agent`;
- the section opened automatically while no Agent was selected;
- both ACTIVE Agents were listed;
- Provision remained disabled until an explicit Agent was selected.

This preserves the V1 rule: normal one-ACTIVE-Agent use hides Agent management;
ambiguous selection is advanced and explicit.

## Bilingual + visual QA

Task flow uses Chinese-primary + concise English-secondary text for:

- shell navigation,
- Task workspace title,
- provisioning labels/actions,
- Task states,
- Run / Abandon / Cancel / Recover,
- Agent / worktree / incarnation / evidence facts.

The provisioning surface uses an art-directed Mission Control composition with a
dark Goal→Task→Worktree geometry panel and a separate Runtime-owned form surface.
It does not alter lifecycle or ownership semantics.

Desktop effective viewport:

```text
~1140 px content width
horizontal overflow: none
Vite error overlay: false
browser console/runtime issues: 0
```

Narrow effective viewport:

```text
628 × 880 CSS px
6 workspace navigation items visible
right Runtime inspector: hidden
provisioning card: single column
art panel height: 170 px
horizontal overflow: none
browser console/runtime issues: 0
```

## Authority boundary

The browser never creates Agent, Resource or ResourceClaim objects directly.

Provisioning calls only:

`POST /tasks/provision`

Pending abandonment calls only:

`POST /tasks/{task_id}/abandon`

Task detail re-reads:

- `GET /tasks/{task_id}`
- `GET /tasks/{task_id}/worktree` only while Task state can own an active
  worktree.

Terminal Tasks do not probe the active-binding route, avoiding expected 409
transport noise while preserving Runtime truth.

## Result

**PASS** — the beginner Task path now closes:

```text
Goal + instruction + workspace
  → atomic Runtime provisioning
  → Pending Task
  → Run or Abandon
```

without exposing Agent/Resource/Claim wiring in the normal flow.
