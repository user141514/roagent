# Operator Inventory Browse Smoke

## Scope

Live localhost browser verification for RoAgent V1.4 browse-first Mission Control object selection.

Branch: `feat/operator-inventory-v1`

## Isolated Runtime state

A disposable schema-v3 Runtime database was created under the Windows temporary directory with:

- 1 active Agent,
- 2 Goals,
- 2 pending Tasks,
- 1 Artifact,
- 1 Channel.

Before browser selection, durable ledger counts were:

```text
commands:          9
command_receipts:  9
events:            9
```

## Desktop browse flow

Mission Control loaded authoritative inventories through:

- `GET /agents`
- `GET /goals`
- `GET /tasks`
- `GET /artifacts`
- `GET /topics`

Observed inventory state:

```text
Goals      rows=2  selected after click=1  detail=true
Tasks      rows=2  selected after click=1  detail=true
Artifacts  rows=1  selected after click=1  detail=true
Channels   rows=1  selected after click=1  detail=true
```

Each workspace retained exactly one `Advanced: open by ... id` fallback while normal selection used human-readable inventory rows.

All tested desktop views had:

- horizontal overflow: none,
- Vite error overlay: false,
- captured runtime/console issues: none.

After clicking one row in each of the four inventories, authoritative SQLite ledger counts remained exactly:

```text
commands:          9
command_receipts:  9
events:            9
```

Therefore inventory selection is a pure read projection and does not create a hidden lifecycle/mutation command.

## Narrow-layout QA

Effective viewport: approximately `628 × 880` CSS pixels.

Task inventory observations:

- 6 Mission Control workspace navigation items visible,
- 2 Task inventory rows visible,
- each row width approximately 567 px,
- right authoritative inspector hidden by responsive policy,
- horizontal overflow: none.

## Relation selection

Opaque ids are no longer the primary relation input where an inventory exists:

- Artifact registration selects an owning Task by human-readable Task title/state;
- Task Artifact projection selects a Task;
- Channel subscription selects an Agent by name/state.

Exact-id inputs remain available only as diagnostic fallback.

## Authority invariant

Frontend inventory arrays are disposable read projections only.

Selecting a row performs the existing detail GET path. No inventory row click starts, cancels, activates, subscribes, acknowledges or otherwise mutates Runtime state.

## Engineering gates

After browse-first integration:

- full Python suite: **138 passed**;
- Ruff: clean;
- strict TypeScript typecheck: passed;
- Vite production build: passed;
- `git diff --check`: clean.

## Result

**PASS** — normal Mission Control browsing no longer requires memorizing opaque ids for Goal, Task, Artifact or Channel selection, while Runtime Core remains the sole durable authority.
