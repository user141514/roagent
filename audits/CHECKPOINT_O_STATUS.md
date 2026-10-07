# Checkpoint O Status — Mission Control Operability Hardening

Status: **PASS / ON_PLAN**

Date: 2026-10-07  
Branch: `feat/mission-control-bilingual-v2`  
Authority: `docs/MISSION_CONTROL_OPERABILITY_V1_SPEC.md`

## Independent review

Checkpoint O was executed as an independent **read-only OMP** review through Orca.

The first three review passes deliberately found real concurrency defects:

1. recovery UI unlocked before authoritative Agent refresh completed;
2. recovery reused aggregate inventory refresh, so unrelated inventory failures
   could prevent Agent state from being committed;
3. an older aggregate Agent request could complete after a newer recovery read
   and overwrite CONFIGURED/ACTIVE truth with stale CREATED data.

Each blocker was fixed and covered by a focused regression test before the next
review.

The final independent verdict is:

> **PASS / ON_PLAN**

No correctness blocker remains.

## Accepted invariants

- Runtime Core remains the sole Agent lifecycle acceptance authority.
- Mission Control only requests existing create/configure/activate transitions.
- No Agent is silently activated by Task provisioning.
- CREATED recovery is configure -> activate.
- CONFIGURED recovery is activate only.
- Multiple recoverable Agents require explicit selection.
- Finalized-only inventory requires explicit bootstrap of a new local Agent.
- Recovery cannot settle before a dedicated authoritative Agent inventory reread.
- Agent inventory freshness gates both recovery and Task provisioning.
- Aggregate and dedicated Agent reads share one monotonic generation fence.
- Older Agent responses cannot overwrite a newer authoritative projection.
- Agent-read failure leaves the inventory non-fresh and therefore non-actionable.
- `/.roagent/` is local Runtime state and is excluded from source tracking.
- No backend/API/OpenAPI/generated-client/Electron/Tauri scope entered this slice.

## Regression coverage

Frontend recovery tests now cover:

1. zero-Agent / already-active no-op policy;
2. CREATED configure + activate;
3. CONFIGURED activate-only;
4. explicit candidate set for multiple recoverable Agents;
5. finalized-only explicit bootstrap;
6. Agent refresh commits independently of unrelated inventory failure;
7. older Agent refresh cannot overwrite a newer authoritative response;
8. partial failure cannot settle before authoritative inventory refresh completes.

Result: **8 passed**.

## Live browser evidence

A disposable schema-v3 Runtime with exactly one CREATED Agent was served with the
production-built Mission Control.

The real browser UI showed the bilingual recovery card and enabled Restore Agent.
The button was clicked in the browser. Runtime events then recorded:

1. `agent.created`
2. `agent.configured`
3. `agent.activated`

Authoritative Agent state became ACTIVE and the recovery card disappeared after
inventory refresh.

## Full gates

- `npm --prefix frontend test` — **8 passed**
- `npm --prefix frontend run typecheck` — PASS
- `npm --prefix frontend run build` — PASS
- `uv run pytest -q` — **190 passed**
- `uv run ruff check .` — PASS
- `git diff --check` — PASS

The only warning remains the pre-existing Starlette/httpx deprecation warning.

## Acceptance

Checkpoint O is accepted as **PASS / ON_PLAN**.

Phase 18 — Mission Control operability hardening is complete.
