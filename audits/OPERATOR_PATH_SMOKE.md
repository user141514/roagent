# Real Operator Path Smoke

## Scope

Production local operator path at main commit `7bd6bb8` using the Phase 8 FastAPI Supervisor routes and the production `CodexExecAdapter`.

The smoke used an Orca-created disposable worktree:

`C:/Users/Administrator/orca/workspaces/roagent/operator-smoke-v1`

and an isolated Runtime Core database:

`C:/Users/Administrator/AppData/Local/Temp/roagent-operator-smoke-20261006.sqlite3`

## Operator path

The production daemon was started with:

```text
uv run roagent --db <smoke-db> serve --host 127.0.0.1 --port 8017
```

The smoke then used only HTTP operator routes to:

1. create one ManagedAgent,
2. configure + activate it,
3. create one ActionTask whose title was the Codex prompt,
4. create one `worktree` Resource for the disposable checkout,
5. claim that Resource for the Task,
6. call `POST /tasks/{task_id}/run`.

Task id:

`task_2163534be246440db6a72674945206de`

Execution incarnation:

`inc_e608a79c786e4359a6539b7ea563e96e`

## Real Codex effect

The production Codex adapter created exactly one marker file in the disposable worktree:

`OPERATOR_SMOKE_OK.txt`

Exact bytes:

```text
OPERATOR_SMOKE_OK\n
```

`git status --short` showed only:

```text
?? OPERATOR_SMOKE_OK.txt
```

No tracked file was modified.

The HTTP run response was authoritative Task state:

- state: `succeeded`
- result: `{"text":"OPERATOR_SMOKE_OK"}`
- evidence observation: `obs_337fbd6e769b41e2a6073646b3a02bdc`

## Runtime ownership/release evidence

Runtime Core reconstruction from the same database proved:

- ResourceClaim `claim_38159f501e564ce3b6a89bb1a5c28b6a` was released,
- no active ResourceClaim remained for the worktree Resource,
- liveliness lease `lease_77efd8469640489284dd6ba4ef2efec7` was released,
- terminal evidence kind was `adapter.result`,
- terminal evidence value was `{"text":"OPERATOR_SMOKE_OK"}`.

The ResourceClaim and lease shared the terminal release timestamp:

`2026-10-06T06:57:30.570032+00:00`

## Restart reconstruction

The production daemon was stopped and port 8017 was confirmed closed. A fresh daemon process was started against the same SQLite database.

After restart:

- `GET /health` returned `ready=true`,
- `GET /tasks/task_2163534be246440db6a72674945206de` returned the same:
  - `state=succeeded`,
  - result `OPERATOR_SMOKE_OK`,
  - execution incarnation,
  - evidence observation id.

This proves the operator route did not become a second state owner: the fresh daemon reconstructed the same Task from Runtime Core persistence.

## Verdict

**PASS**

The supported local operator path can now drive a bounded real Codex Task end-to-end through the production daemon while preserving Runtime Core authority, resource ownership, liveliness release, evidence, and restart reconstruction.
