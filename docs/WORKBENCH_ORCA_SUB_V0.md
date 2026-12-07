# RoAgent Workbench V0: Claude × Codex × Orca-sub

**Date:** 2026-10-12, PC2 Windows. **Status:** V0 + V1 external read-only inventories implemented; worker dispatch deliberately not enabled.

## Outcome

One RoAgent operating shell that unifies project intent, Git worktrees, Runtime Task ownership, external Orca runtime observation and future child-agent supervision without creating multiple independent authorities.

The user wants the **Claude/Codex/Orca strengths combined** into a practical foundation for Orca-sub. This does NOT mean copying proprietary components or blindly running full-autonomy agents.

## Local evidence and research sources

- Claude Desktop 2.16120.0: inspectable app.asar 41,811,318 bytes, 392 packaged entries and renderer/Cowork assets. Claude Projects group tasks with files, instructions and persistent context.
  https://support.claude.com/en/articles/14116274-organize-your-tasks-with-projects-in-claude-cowork
- Codex Windows App 26.1007.2314.0: actual installed desktop code resources, separate application ASAR, CSS and frontend. Product supports project switching, parallel threads, worktrees, and diff/review.
  https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan
- Orca installed on PC2: local app.asar is 135,370,175 bytes, 3087 packaged files and 12 CSS files; includes independent orchestration, worktree, terminal and worker modules. At inspection time, orca status --json returned installed but runtime not_running.
  https://www.onorca.dev/docs/model/worktrees
  https://www.onorca.dev/docs/cli/orchestration

No user chat, credentials, proprietary fonts, or commercial application JS modules were transferred to RoAgent.

## Separation of object responsibilities

| Concern | Best source of patterns | Proposed RoAgent role | Acceptance authority |
|---|---|---|---|
| Project context | Claude Cowork | Goal, acceptance criteria, file/artifact context | Runtime Core for RoAgent Goal/Task |
| Parallel coding | Codex App | Per-worktree Task/thread and diff review | Git for checkout facts; Runtime for claim |
| Tree of workspaces | Orca | Repo/worktree/child workspace hierarchy | Orca lineage as external read-only evidence |
| Execution | Orca orchestration | Run, subtask, dispatch, worker and inbox links | Orca dispatch facts; Runtime for RoAgent Task |
| Review | Codex + Orca | Diff, event and accepted observations | Runtime accepted Task terminal evidence |

Orca parent/child worktrees are **navigation lineage**, not automatically Git-branch ancestry. External app status or a path match is never permission to seize a ResourceClaim.

## Identity model / composition gate

- RoAgent Task = stable task_id, command_id and incarnation_id.
- RoAgent resource = stable resource_id and canonical physical local worktree identity.
- Git worktree = repo common-dir, path, branch/ref and host.
- Orca external task = runtime identity, Run ID, Orca Task ID and Dispatch attempt ID.
- Worker session = dispatch context, terminal handle, verified execution host and process incarnation.

Existing authoritative contracts:
- docs/RUNTIME_V1_SPEC.md
- docs/RUNTIME_V1_6_WORKTREE_IDENTITY_SPEC.md
- docs/MISSION_CONTROL_KNOWN_WORKTREE_V1_SPEC.md
- AGENTS.md

**Important invariant:** Runtime Core is the only writer accepting RoAgent Task state, resource ownership and successful completion. Orca governs its own dispatch internals. Worker output is reported evidence, never enough to mark a RoAgent Task SUCCEEDED.

**Counterexample:** a worker prints DONE, loses the connection before dispatch ACK, and a retry silently starts another worker on the same checkout. A UI that trusts terminal exits will mark task success and release its worktree while the old worker is still writing. A correct bridge must persist external dispatch identity, fence stale incarnations, reconcile UNKNOWN effects, and never retry ambiguously.

V1.6 currently protects only local host worktrees. Remote Orca hosts require explicit host-scoped canonical identity; do not merge worktrees across hosts merely because their path labels match.

## V0 actually implemented

- src/roagent/orca_status.py: bounded non-mutating external status probe, no browser/terminal/user chat access and no Orca launch.
- src/roagent/api.py: GET /integrations/orca/status with allowlisted installed/reachable/app_running/runtime_state/graph_state/observed_at/reason fields; never calls Runtime mutations.
- frontend/vite.config.ts and generated OpenAPI client: typed same-origin integration.
- frontend/src/orchestration-projection.ts: read-only known worktree/task/agent projection from Runtime Core.
- frontend/src/components/orchestration-workbench.tsx: dedicated bilingual Workbench, selected worktree context, Runtime claim identity, Orca external status and five honest Orca-sub readiness checks.
- frontend/src/workbench.css: independent compact light/dark responsive layout, compatible with previous Claude-inspired theme.
- frontend/src/App.tsx, components/mission-shell.tsx, ui-copy.ts: navigation + read-only inspector.

**Deliberately absent:** Orca worker spawn, git worktree create/delete, terminal sending, duplicate Task authority, account interactions, or dynamic remote-host write access.

## V0 verification

- Python 5/5 new unit + API tests pass (missing CLI, offline, running, timeout/bad JSON, no Runtime events).
- Frontend 39/39 tests pass, including three Worktree projection tests. TypeScript/Vite build and Ruff pass.
- Headless real browser verifies 7 navigation entries, Workbench route, 5 Orca-sub readiness rows, real Orca not_running status, light/dark theme persistence, mobile 390px layout without horizontal overflow, Tasks navigation.
- Browser API uses D:/Tools/roagent-ui-preview/isolated-preview.sqlite3 rather than production database. No lasting deployment implied.

## V1 implemented: actual Orca inventory (2026-10-12)

Orca headless Runtime was started on PC2 with --no-pairing for observation.
Actual installed Orca 1.4.178-rc.2 reported:
- 5 registered Projects, 6 managed Worktrees and 0 active Terminals;
- Project list schema: result.projects, each with id/displayName/kind;
- Worktree list schema: result.worktrees, totalCount/truncated, with id,
  projectId, hostId, path, branch, parentWorktreeId, main/archived flags;
- Terminal list schema: result.terminals, totalCount/truncated and
  hostScope.hostIds (currently [local]). No terminal content was copied.

Implemented:
- src/roagent/orca_inventory.py: allowlisted, bounded, read-only
  Orca CLI queries. Preflight status and separate Project/Worktree/Terminal
  commands; 4s per-list timeouts, 100 items/section and 1 MB response cap.
  Unknown counts remain null, not zero, when a section fails.
- GET /integrations/orca/inventory and generated TypeScript client.
- frontend/src/components/orca-project-browser.tsx: external Project list,
  per-project Worktrees, parent-child lineage, local host/branch/path and
  actual Terminal count. Explicit external source marker, no resource claim.
- Workbench Orca refresh observes both independent status and inventory,
  with stale-request fencing and failures rendered as unknown.
- frontend/vite.config.ts: explicitly proxies /worktrees to Runtime API.
  Real browser testing caught a missing route that had returned Vite HTML
  instead of JSON. This was fixed with a regression test.
- Tests: 5 inventory-focused Python tests, one Vite routing regression;
  real HTTP acceptance returned 5 / 6 / 0, all JSON, and real Chromium
  selected project cs_work showing its main + one child worktree.
- The Runtime preview is a disposable isolated database. Its own known
  worktrees are zero; it does **not** silently adopt Orca's six entries.
  No Orca workers, terminals or automations were started by this feature.
- Security observation: even with --no-pairing, the temporary headless Orca
  service listened on 0.0.0.0:6768. Its entire test process tree was stopped
  immediately after evidence collection. The port is no longer listening.
  **Future supervised Orca-sub execution must explicitly restrict service
  reachability before leaving a headless daemon resident.**
- Real-browser QA detected a missing Vite proxy for /worktrees; the endpoint
  had been returning HTML rather than the Runtime JSON. Added the proxy route
  and a regression test; verified actual HTTP 200 application/json responses
  for /worktrees, /integrations/orca/status and /integrations/orca/inventory.
- Six explicit Orca-sub readiness gates now include a separate network/permission
  boundary; Orca being reachable is insufficient to enable dispatch.
- Browser also verified the offline fallback after stopping Orca: Project,
  Worktree and Terminal counts render unknown, never a fabricated zero.
- Complete Python suite: 224 tests pass. Frontend: 40 tests pass;
  TypeScript/Vite build, Ruff, real Chromium desktop/mobile acceptance pass.

**Authority note**: There is no implicit identity match between Orca's
hostId+path and Runtime's canonical ResourceClaim. User-visible source
lists remain separate until a future backend-verified, host-scoped join
exists. Future cross-host worktrees must not use naive path equivalence.

## Next transitions / acceptance

### V2: controlled dispatch bridge

Under explicit user action, Runtime first accepts a durable ActionTask command and exclusive worktree claim. The Orca adapter then creates or resolves external Run/Task/Dispatch and records the immutable mapping from Runtime task/incarnation to Orca dispatch attempt. Stable command replay must not create duplicate workers. Missing ACK means UNKNOWN, not safe-to-retry.

Acceptance: one successful supervised child agent and credible settlement evidence; conflicting worktree claims rejected; stale dispatch IDs fenced; restart reconciliation; terminal idle or LLM text alone never accepted as completion.

**Security warning:** Orca ships with launch options that can bypass agent approvals. Do not silently activate full-autonomy settings from its GUI/CLI. A permission policy, worktree sandbox boundary, output evidence and user-visible approval semantics are mandatory before V2.

### V3: child tree + work-review inbox

Read-only Project → Worktree → Run → Task → Dispatch → Worker navigation, parent-child context, worktree-scoped diff/review, decision gate, escalation and cleanup. Never auto-delete main checkout or unmerged/dirty unique work.

## Why chain

Read-only workbench + Orca state
→ visibility without extra authority
→ durable host/worktree/dispatch identity binding
→ bounded Orca-sub worker supervision under Runtime claims
→ coherent multi-agent system within one shell.
