# Phase 22 Durable Task Evidence Acceptance

Status: implementation complete, pending Checkpoint S acceptance

Date: 2026-10-07  
Branch: `feat/mission-control-bilingual-v2`  
Authority: `docs/MISSION_CONTROL_TASK_EVIDENCE_V1_SPEC.md`

## Problem

Terminal Tasks already persist one accepted `evidence_observation_id`, but the
normal operator surface previously showed only the opaque observation id.

A proven execution failure could therefore be durably FAILED while Mission
Control still presented the transport text `Internal Server Error` as the most
visible explanation.

## Runtime projection

`RuntimeCore.get_task_evidence(task_id)` is Task-scoped and read-only.

It:

- validates Task existence;
- returns `None` before terminal evidence is bound;
- loads exactly `Task.evidence_observation_id`;
- proves evidence `subject_id` matches the Task;
- proves evidence `incarnation_id` matches the Task incarnation;
- raises `RuntimeInvariantError` rather than displaying corrupted cross-Task or
  cross-incarnation durable data.

It does not search Events and does not infer lifecycle from evidence.

## Operator parity

Added read-only surfaces:

- CLI: `roagent task evidence --task-id <id>`;
- FastAPI: `GET /tasks/{task_id}/evidence`;
- generated OpenAPI / TypeScript: `TaskEvidenceView | null`.

Missing Task uses the existing `TaskNotFoundError` mapping.

No generic observation-list endpoint was introduced.

## Mission Control

The selected Task sheet now has a **终态证据 / Terminal evidence** card.

The card reads only the Task-bound evidence endpoint and shows:

- concise bilingual explanation;
- observation kind;
- source;
- observed time;
- normalized durable value.

Known evidence kinds have bounded explanations for:

- `adapter.result`;
- `adapter.cancelled`;
- `adapter.lost`;
- `adapter.start_rejected`;
- `operator.external_effect_quiescent`.

Evidence has its own selected-Task generation gate. A late Task A evidence
response cannot populate Task B.

Task lifecycle continues to come only from the authoritative Task projection.

## Failed-Run presentation

After the long Run request settles, Mission Control rereads the authoritative
Task and its evidence.

When the final Task state is FAILED, the durable lifecycle/evidence conclusion
wins over the generic transport error. Mission Control displays:

`任务已失败；Runtime 已记录持久化失败证据 · Task failed; Runtime recorded durable failure evidence`

This does not mask UNKNOWN execution. A Run transport error still remains
visible when the authoritative Task does not close as FAILED.

## Real browser acceptance

Disposable schema-v3 database:

`C:\Users\Administrator\AppData\Local\Temp\roagent-phase22-evidence.sqlite3`

Task:

`task_49beae9e0034489bb99f1ffe4d1699ab`

A custom disposable adapter rejected start with:

`AdapterStartRejected("phase22 synthetic preflight rejection")`

### Before Run

Authoritative Task state was PENDING.

`GET /tasks/<id>/evidence` returned JSON `null`.

The production-built Mission Control showed:

- Pending;
- Run / Abandon controls;
- Terminal evidence empty state;
- active worktree binding.

### Browser Run

The real Edge Task page invoked Run.

Runtime Core committed:

- FAILED Task state;
- incarnation `inc_5e7a986ac4d84bd4bcbee2e8847376de`;
- evidence `obs_578e81a11cde4f42905b464d820d31f7`.

Evidence read-back:

- classification: `observed`;
- source: `agent-adapter`;
- kind: `adapter.start_rejected`;
- exact Task id and incarnation binding;
- value:
  - `external_effect_started=false`;
  - `rejected=true`;
  - reason `phase22 synthetic preflight rejection`.

The active worktree claim was released.

The browser showed:

- `失败 / Failed`;
- durable-failure-recorded message;
- explanation:
  `执行在外部副作用发生前被明确拒绝：phase22 synthetic preflight rejection`;
- English explanation:
  `Execution was explicitly rejected before any external effect started: phase22 synthetic preflight rejection`;
- strict evidence kind/source/time/value;
- no active worktree binding.

Browser read-back explicitly confirmed:

- `hasFailed=true`;
- `hasReason=true`;
- `hasInternalServerError=false`;
- `hasFailureRecorded=true`.

## Restart acceptance

The rejecting daemon was stopped while preserving the SQLite database.

The same SQLite database was then served by a fresh normal `roagent serve`
process with the production-built Mission Control.

API read-back reconstructed the exact same:

- FAILED Task;
- evidence observation id;
- incarnation;
- `adapter.start_rejected` value.

A fresh Edge tab selected the existing Task without running it again.

Browser read-back confirmed:

- FAILED state reconstructed;
- rejection reason reconstructed;
- no `Internal Server Error`;
- no active worktree;
- corrected bilingual explanation punctuation;
- evidence kind/source/time/value reconstructed solely from durable Runtime data.

## Focused gates before Checkpoint S

- Runtime evidence projection/API/CLI focused tests — **7 passed**
- frontend tests — **18 passed**
- TypeScript typecheck — PASS
- production build — PASS

Full repository gates are run immediately before Checkpoint S.
