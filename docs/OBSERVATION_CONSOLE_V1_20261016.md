# RoAgent Observation Console V1 — 2026-10-16

## Product decision

The user rejected the prior seven-section Advanced Console. It was built
around developer infrastructure before any end-to-end real user task had been
observed, and it made the next action less clear.

**The only user-visible observation sections are:**

1. 时间线 (Timeline): dated records in reverse time order.
2. 事实 (Facts): show precisely what a selected record proves, its owner
   source, and optional raw identity fields on explicit expansion.
3. 图谱 (Graph): group actual recorded events and observed snapshots by source
   and identity. Connections within a chain mean same object, time order only,
   NOT proven cause/effect. Explicit Chat→Work handoff references are identified.

These are read-only surfaces. Execution remains in Studio Chat/Work. The Settings
footer points to 观察台 instead of a separate operational dashboard.

## Provenance and boundaries

Source | Authoritative owner | Observed data | Does NOT prove
---|---|---|---
Runtime | Runtime Core SQLite event ledger | /events (newest 140) | That any historical event was a full paid/real user task
Chat | Studio Chat SQLite writer | most recent six conversations, event records and durable turn states | That a completed model reply caused code changes or finished a Task
Work | Studio Work Handoff SQLite owner / live PTY manager | read-only recent handoff snapshots; terminal process snapshots | Terminal readiness, command history, or task success

The Work Handoff owner received one new **SELECT-only** method `list_recent`.
The loopback-, origin- and owner-key-guarded
`GET /studio/observations/handoffs` reads those records without reconciling
PTY identities or modifying any handoff state. Existing Work/Chat endpoints,
command acceptance, auth, resource claims, handoff lifecycle and Runtime Core
remain unchanged. API schema was regenerated using the official script.

Chat streaming delta chunks are skipped because a token fragment is not a
meaningful milestone. The UI shows both durable Chat state transitions and
an explicitly marked latest-turn **snapshot**. It caps one conversation's
fetched Chat events at the existing backend page length; a warning is shown
if the first page reaches that length.

No private Chat message bodies, model replies, arbitrary Runtime event payload
or Work task/review text is copied to UI evidence summaries. A reviewed Work
handoff may expose its output SHA-256 digest as a provenance fingerprint, but
the digest alone does not prove that a task met its acceptance criteria. The UI limits the
number of displayed records and clearly warns when a source cannot be read.
A missing observation is NEVER shown as proof that nothing was executed.

## Live behavior

- Requery actual owners when entering the console; refresh explicitly or
  automatically approximately every 7 seconds while the console is mounted,
  including Electron windows that are not currently foregrounded.
- Use an AbortController so older/stale observations cannot replace a newer
  result or update a console already unmounted.
- No POST/PATCH/DELETE, model calls, terminals or Task commands are generated
  by the observation console.
- The legacy seven-section React surface remains in source temporarily for
  safe rollback but is unreachable from the normal entry point. It must not
  be restored without an explicit user request.

## Evidence and acceptance

- Unit projection tests prove honest empty state; correct Core/Chat event
  provenance; Work/terminal snapshots never claim Task completion; sorting;
  per-source per-object grouping; omission of private raw contents.
- Backend TestClient verifies owner-key and origin checks, that repeated
  observation GETs do not call handoff reconciliation or change Runtime ledger,
  and separation from an actual disposable Core goal event.
- Actual isolated Electron QA checks exactly three nav sections, empty history,
  an explicit *disposable* goal event reflected in Timeline/Facts/Graph,
  a *disposable* Work Handoff snapshot (no terminal created), and 390px width,
  then returns to Studio with no unauthorized extra mutations.
- QA fixtures are **not** a real task completion test. The next task is
  user-operated: run one genuine workflow in Studio Chat and/or Work, then
  compare the observed timeline/facts/graph and confirm exactly what the
  available receipts prove. Do not assume this acceptance happened yet.

Recorded screenshots are saved under
`D:/Tools/roagent-ui-preview/roagent-electron-chat-work-evidence/`
with prefix `O00`–`O04`.

## Interruption recovery / real-task test frontier (2026-10-16)

The live code and desktop owner were rechecked after a conversation connection
break. Source checkout is still `E:/roagent`, branch
`feat/mission-control-bilingual-v2`, HEAD `5975a5d`, with pre-existing
dirty and untracked work preserved (no reset, rebase or merge).

- Live owner Electron PID 54984; owned Python backend PID 40392, local API
  `127.0.0.1:64971`; front-end listener `127.0.0.1:64982`.
  Both backend `/health` and Git source-root observation succeeded.
- The live front-end returns HTTP 200 and serves the compiled JS asset
  `index-BlWXIARu.js`; the asset includes the actual three Chinese headings
  `时间线`, `事实` and `图谱`. Do not rely only on a prior isolated QA build.
- On the actual backend, read-only counts were **9 Runtime Core events,
  0 Chat conversations, 0 Work handoffs, 0 live terminals**. All nine Core
  events occurred on 2026-10-07 and comprise Agent creation/configuration/
  activation, Goal creation, Task creation, Resource creation/claim/release,
  and Task cancellation. There are **no `task.started` or
  `task.succeeded` events** in this observed sequence. It is not evidence
  of a successfully executed user task.
- Current final-bundle isolated Electron test
  `ROAGENT_QA_ADVANCED_CONSOLE=1 node scripts/qa_electron_chat_work.cjs`
  passed again: exactly three tabs, honest empty state in its disposable DB,
  disposable goal and handoff updates, Fact/Graph read-back, responsive 390px
  layout, and explicit release of its disposable Electron origin.
- The existing safe restart dry run returned
  `VERIFIED_OWNER_AND_ZERO_ACTIVE_SESSIONS=true`, so no interruption
  or forced replacement of the live RoAgent process is required.

**First unresolved transition:** the user will personally execute a **real**
task in Studio, then inspect Timeline → Facts → Graph. The first low-risk
test should be a genuine Studio Chat turn (which emits durable Chat events);
the expected Core events may remain unchanged because Chat and Runtime Task
have separate authorities. A raw Work shell command does **not** by itself
create durable handoff evidence. If the user wants to test Work,
use an explicit Chat-to-Work handoff and review; then distinguish
`prepared/attached/reviewed` snapshots from actual execution proof.
Never fabricate completion evidence or run this real task on the user's behalf.

A later OMP REA-inspired Codex Chat transport patch is recorded in
`docs/OMP_LONG_TURN_REA_AUDIT_20261016.md`. If a streamed reply remains
UNKNOWN, the user can choose to prepare a new continuation draft; the
original turn stays UNKNOWN, and any explicitly sent continuation is
a separate Chat turn. Its appearance in Timeline/Graph is not a
retroactive completion of the original turn.
