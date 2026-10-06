# Checkpoint L — V1.7 Runnable Task Provisioning Acceptance Status

## Scope

Accept the runnable Task provisioning slice defined by:

- `docs/RUNTIME_V1_7_TASK_PROVISIONING_SPEC.md`
- Phase 15 in `docs/IMPLEMENTATION_PLAN.md`

Candidate branch: `feat/task-provisioning-v1`

## Delivered boundary

V1.7 closes the first beginner-facing execution-preparation flow:

```text
Goal + Task instruction + local workspace
  -> one Runtime Core provision command
  -> ACTIVE Agent selection/bootstrap
  -> PENDING Task
  -> canonical worktree Resource
  -> exclusive ResourceClaim
  -> Run or Abandon
```

The slice includes:

- PENDING -> CANCELLED abandonment without adapter cancellation;
- atomic Task provisioning;
- deterministic V1 Agent selection;
- first-use `Local Agent` bootstrap only when zero Agents exist;
- canonical worktree Resource reuse under V1.6 ownership rules;
- CLI / FastAPI / OpenAPI / generated TypeScript surfaces;
- authoritative Task->worktree projection;
- bilingual, art-directed Mission Control Task flow;
- real browser provision -> abandon and provision -> run evidence.

No planner, task decomposition, Agent bidding, Electron shell or automatic retry was added.

## Coordinator executable evidence

Before independent review:

- full Python suite: **165 passed**;
- Ruff: clean;
- strict TypeScript typecheck: passed;
- Vite production build: passed;
- `git diff --check`: clean.

Real browser evidence is recorded in
`audits/TASK_PROVISIONING_OPERATOR_SMOKE.md`.

The browser smoke proved:

### First-use provision -> abandon

- zero Agents initially;
- provisioning bootstrapped exactly one ACTIVE `Local Agent`;
- normal form exposed no Agent chooser;
- Task entered `pending`;
- authoritative worktree locator/resource/claim were shown from Runtime API;
- actions were exactly `运行 / Run` and `放弃 / Abandon`;
- abandon produced `cancelled`;
- worktree claim released;
- active worktree binding disappeared.

### Existing Agent provision -> run

- the single ACTIVE `Local Agent` was reused;
- normal form still exposed no Agent chooser;
- Task entered `pending`;
- `运行 / Run` executed through Supervisor + FakeAgentAdapter;
- Task reached `succeeded`;
- accepted terminal evidence was recorded;
- active worktree binding disappeared after terminal transition.

### Agent ambiguity

With two ACTIVE Agents in the disposable smoke database:

- Advanced Agent selection appeared;
- it opened automatically while unresolved;
- both ACTIVE Agents were listed;
- Provision remained disabled until explicit selection.

### Presentation

- Chinese-primary + concise English-secondary labels were present on the shared shell and Task flow;
- desktop and narrow layouts had no horizontal overflow;
- no Vite error overlay;
- browser runtime/console issues: **0**.

## Independent OMP audit

Run: `run_5abba0eeb16b`

Task: `task_12965b08547f`

Dispatch: `ctx_e3b3e8bcf68d`

Reviewer provider: **OMP**

Verdict: **PASS / ON_PLAN**

Blocking findings: **none**.

The reviewer independently confirmed:

1. provisioning is one rollback-safe Runtime Core transaction;
2. failures do not leave partial Agent/Task/Resource/Claim/event state;
3. PENDING abandonment is Runtime Core-owned and cannot cancel external work;
4. abandonment releases the worktree claim;
5. V1 Agent selection is deterministic rather than a hidden scheduler;
6. zero-Agent bootstrap does not occur when existing unusable Agents are present;
7. multiple ACTIVE Agents are not silently selected;
8. V1.6 canonical worktree ownership remains authoritative;
9. command replay is receipt-backed and duplicate-safe;
10. API/UI remain thin projections rather than compensation/state owners;
11. V1.5 UNKNOWN / pre-dispatch semantics remain intact;
12. branch scope contains no Electron drift.

Independent executable evidence:

- focused provisioning/abandon/resource-claim/UNKNOWN/API/CLI checks:
  **47 passed**;
- full Python suite: **165 passed**;
- Ruff: clean;
- strict TypeScript typecheck: passed;
- Vite production build: passed;
- branch-range diff check: clean.

## Non-blocking risk

The full suite still emits the pre-existing Starlette TestClient/httpx
deprecation warning. It is unrelated to V1.7 correctness.

## Gate

Checkpoint L is **ACCEPTED: PASS / ON_PLAN**.

RoAgent V1.7 runnable Task provisioning is complete at the stated boundary.
