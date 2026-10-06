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

## Post-fix default launcher revalidation

After the bounded smoke above, commit `cffcfdf` corrected the Windows default Codex launcher path so the adapter resolves the real user-installed Codex CLI instead of an Explorer shim. Checkpoint C independently re-ran the unoverridden default path and verified that it resolves Codex CLI 0.149.1 at `C:\\Users\\Administrator\\.codex\\tools\\bin\\codex.CMD` and launches cleanly through `create_subprocess_exec`.

The original bounded vertical smoke remains the end-to-end Task 5.4 evidence. The post-fix revalidation closes the launcher-specific regression without changing the accepted Runtime Core semantics.

## Verdict

**PASS**

Task 5.4 is accepted. Checkpoint C subsequently passed independent code/architecture and plan-drift audits.
