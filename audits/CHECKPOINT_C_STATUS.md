# Checkpoint C Audit Status

## Scope

Changes after Checkpoint B through commit `cffcfdfe307a7b83b2b3cabe51cc071ebec794aa`.

Covered surfaces:
- minimal CLI / FastAPI / generated TypeScript client / read-only browser inspector,
- single-worktree Task binding,
- real `CodexExecAdapter`,
- provider-local subprocess registry,
- cancel/observe/process-loss behavior,
- liveliness lease acquisition and renewal,
- real Codex vertical smoke and the post-fix default launcher path.

## Local executable evidence

At the Checkpoint C candidate:
- `uv run pytest` -> 59 passed,
- `uv run ruff check src tests` -> all checks passed,
- `npm --prefix frontend run typecheck` -> passed,
- `npm --prefix frontend run build` -> passed,
- `git diff --check` -> clean.

## Independent Orca code / architecture audit

Verdict: **PASS**

The reviewer independently read `ce17666..cffcfdf`, re-ran the suite, typechecked the frontend, exercised live FastAPI and Codex launch paths, and probed replay/lease/registry/UNKNOWN-effect behavior.

The previous default Windows Codex launcher blocker is closed:
- the adapter now resolves the real user Codex CLI rather than an Explorer shim,
- the unoverridden default path was independently launched successfully,
- Runtime Core remains the sole authority for Task/resource/lifecycle state,
- provider subprocess/session state remains adapter-local,
- Task terminal transitions remain evidence-gated,
- lease renewal occurs only from explicit live observations,
- restart/UNKNOWN fencing remains conservative.

Non-blocking risks:
- no automatic reconciliation driver yet for a Task stuck after cancellation transport uncertainty,
- provider-local process registry pruning is still minimal,
- worktree locator identity is textual rather than canonicalized,
- cancellation terminates the direct provider child only,
- the concise Task 5.4 smoke record predates the launcher fix; post-fix launcher evidence is now appended to that record.

## Independent Orca plan-drift audit

Verdict: **ON_PLAN**

The reviewer found:
- no V2/distributed-system leakage,
- no provider-specific state in Runtime Core,
- no second state authority in FastAPI/CLI/frontend,
- no hand-maintained TypeScript runtime model independent of OpenAPI,
- no speculative frontend framework stack beyond the read-only inspector,
- the first real Codex adapter follows the planned provider order and was correctly gated by Checkpoint B.

Non-blocking deferrals remain explicit: additional providers, polished Mission Control controls, process-registry cleanup, worktree locator canonicalization, and the still-unimplemented Topic / ChannelPolicy primitive.

## Gate

Checkpoint C is **ACCEPTED: PASS / ON_PLAN**.

Another provider or richer Mission Control controls are no longer blocked by this checkpoint, but neither is automatically the next step. The shortest remaining V1 kernel gap from the original foundation is Topic / ChannelPolicy with local durable delivery and no second lifecycle owner.
