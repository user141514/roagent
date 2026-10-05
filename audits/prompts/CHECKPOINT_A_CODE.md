# Checkpoint A — Runtime Code Review

Read-only review. Do not modify files.

Read `AGENTS.md`, `docs/RUNTIME_V1_SPEC.md`, the current `src/` and `tests/` at commit `4b4268b`.

Review these invariants:

1. Runtime Core is the only authority for lifecycle, durable Task state and resource ownership.
2. Lifecycle transitions cannot commit from illegal source states.
3. Repeating a command id with the same semantics cannot duplicate effects/events.
4. Reusing a command id with different semantics is rejected.
5. State mutation, command receipt and event ledger stay transactionally consistent.
6. Only one active exclusive claim may exist per resource.
7. Reported evidence cannot finalize a Task; admissible observed evidence is required.
8. Restarting from the same SQLite database reconstructs the same authoritative state.
9. Supervisor and Adapter code cannot directly mutate persistence or authoritative state.

Return only concrete findings with severity and file/symbol evidence. Note missing tests when they could hide a real invariant failure.

Final verdict must be exactly one of:

`PASS`
`PASS_WITH_FIXES`
`BLOCK`
