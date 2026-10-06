# Real Codex Vertical Smoke

## Scope

Task 5.4 acceptance run on 2026-10-06 against RoAgent commit `63f70724460f1212ebd0475b0ef3e58659fe7049`.

Provider:
- Codex CLI 0.149.1 native Windows executable
- `codex exec --json --ephemeral --sandbox workspace-write`
- one Orca-created disposable child worktree at the exact current commit

## Bounded task

Codex was instructed to create exactly one marker file in the bound worktree:

```text
ROAGENT_SMOKE.txt
ROAGENT_CODEX_SMOKE_OK
```

and then reply exactly `ROAGENT_CODEX_SMOKE_OK`.

The disposable worktree was inspected after execution. Its only Git change was the expected untracked marker file; no other file was modified. The worktree was then deleted.

## Runtime evidence

The real provider path completed:

```text
create Agent
-> configure
-> activate
-> create Task
-> create worktree Resource
-> claim Resource
-> Runtime Core accepts Task start + incarnation
-> acquire liveliness lease
-> real CodexExecAdapter execution
-> 29 lease renewals from explicit alive observations
-> adapter.result observation
-> Task succeeded
-> ResourceClaim released
-> liveliness lease released
```

Observed result:

```json
{"text": "ROAGENT_CODEX_SMOKE_OK"}
```

The terminal observation was `classification=observed`, `source=agent-adapter`, `kind=adapter.result`, and was bound to the same Task incarnation.

The marker file content exactly matched `ROAGENT_CODEX_SMOKE_OK\n`.

## Restart proof

After closing Runtime Core and reopening the same SQLite database:

- Task remained `succeeded`,
- result matched the original accepted result,
- evidence observation remained readable,
- ResourceClaim remained released,
- liveliness lease remained released.

## Raw evidence

The machine-readable run record is kept locally at:

`audits/results/CODEX_VERTICAL_SMOKE.json`

That directory is intentionally ignored; this file is the concise committed acceptance record.

## Verdict

**PASS**

Task 5.4 is accepted. Checkpoint C is now the next mandatory gate before another provider or richer Mission Control controls.
