# Checkpoint I — V1.4 Operator Inventory Acceptance Status

## Scope

Accept the read-only operator inventory and browse-first Mission Control slice defined by:

- `docs/RUNTIME_V1_4_INVENTORY_SPEC.md`
- Phase 12 in `docs/IMPLEMENTATION_PLAN.md`

Candidate branch: `feat/operator-inventory-v1`

## Delivered boundary

V1.4 adds only read projections and presentation improvements:

- Runtime Core `list_agents`, `list_tasks`, `list_artifacts`, `list_topics`;
- FastAPI and CLI inventory readers;
- regenerated OpenAPI / TypeScript client contract;
- Mission Control browse-first Goal / Task / Artifact / Channel selection;
- Agent inventory used only as relation context and subscriber selection;
- exact-id lookup retained as diagnostic fallback.

No planner, scheduler, allocation policy, Agent lifecycle workspace, new mutation path, or persistent inventory registry was added.

## Coordinator evidence

Before independent audit:

- full Python suite: **138 passed**;
- Ruff: clean;
- strict TypeScript typecheck: passed;
- Vite production build: passed;
- `git diff --check`: clean.

Real browser evidence is recorded in `audits/INVENTORY_BROWSE_SMOKE.md`.

The browser smoke proved that clicking one item in each Goal / Task / Artifact / Channel inventory left durable SQLite ledger counts unchanged:

```text
commands:          9 -> 9
command_receipts:  9 -> 9
events:            9 -> 9
```

## Independent OMP audit

Run: `run_c4d9ef87b3e5`

Task: `task_1caec448265d`

Dispatch: `ctx_c46b089e148d`

Reviewer provider: **OMP**

Verdict: **PASS / ON_PLAN**

Blocking findings: **none**.

The reviewer independently confirmed:

1. inventory projection order is deterministic (`created_at`, then stable id);
2. each inventory reuses the same single-object `get_*` projection;
3. inventory reads create no command, receipt or event;
4. inventory projections survive restart;
5. FastAPI and CLI are thin Runtime Core readers;
6. committed OpenAPI and generated TypeScript client match the live contract;
7. Mission Control inventory arrays are disposable React presentation state;
8. inventory row selection uses existing GET detail routes only;
9. Agent inventory remains relation/diagnostic context rather than a planner, allocation policy or lifecycle-control workspace;
10. graft-cache cleanup is tooling-only and did not mix product changes.

Independent executable evidence:

- targeted inventory/API/CLI/codegen checks: **6 passed**;
- full Python suite: **138 passed**;
- Ruff: clean;
- Vite production build: passed;
- `git diff --check`: clean.

## Gate

Checkpoint I is **ACCEPTED: PASS / ON_PLAN**.

RoAgent V1.4 browse-first operator inventory is complete at the stated boundary.
