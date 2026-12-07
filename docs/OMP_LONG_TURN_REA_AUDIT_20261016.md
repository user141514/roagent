# OMP long-turn transport REA audit and RoAgent transplant — 2026-10-16

## User request / identity

Goal: inspect the installed OMP agent chain with REA, understand why long
streams survive or resume better, and adapt the safe mechanisms into RoAgent.
Target checkout: E:/roagent, branch feat/mission-control-bilingual-v2,
HEAD 5975a5d at initial inspection. Existing dirty and untracked work is
user-owned; do not reset, rebase, force-push, or remove it.

Recent real RoAgent Chat evidence observed before this implementation:
one Codex conversation contained three turns: UNKNOWN after 70.3s with
504 saved characters; COMPLETED after 18.6s with 75 characters; UNKNOWN
after 81.3s with 579 characters. Those two UNKNOWN records prove that
partial text was received but do NOT distinguish network loss,
RPC parser failure, terminal frame loss, or a model-side interruption.

## Reverse-engineering authority

Installed package:
- OMP 18.8.9, @oh-my-pi/pi-coding-agent, MIT
- Local package: C:/Users/Administrator/AppData/Roaming/npm/node_modules/
  @oh-my-pi/pi-coding-agent
- REA 6.1.0 CLI: C:/Users/Administrator/AppData/Roaming/npm/rea.cmd

REA statically analyzed OMP's packaged RPC source directory:

`rea analyze-javascript-application <installed-package>/src/modes/rpc
 --format toon --token-limit 3000`

Authenticated static Evidence:
`ev_1c6f28556bbc58152a7def9e5e11cc1c1716b5cc01ffa40834ee10877c93894b`
source-directory SHA256
`be8f059d1c8fc82f7a07ac0e40b1bdfd5779dcd444ad9ff3ca33fde800c75b32`.
REA reconstructed 26 local RPC source files and sealed its JavaScript
application/semantic graph. External ../ imports were not included in
this narrow graph, so cross-subsystem relationships are additionally
checked against installed source (not falsely asserted by REA alone).
An earlier full `dist/` REA attempt also finished analysis but its
Markdown formatter failed with `RangeError: Maximum call stack size
exceeded` on the very large output. Do not count that as an exported
complete Evidence bundle.

Relevant installed OMP source (all read-only):
- `src/modes/rpc/rpc-input.ts:43-63`: bad individual newline-delimited
  JSON frames are reported and skipped; subsequent frames keep flowing.
- `src/modes/rpc/rpc-prompt-results.ts:1-60`: a prompt gets its own
  correlation ticket and a terminal `prompt_result` after its owned
  run yields; a late end from an earlier run does not settle a new prompt.
- `src/modes/rpc/rpc-session-settle.ts:1-110`: `agent_end` (run yield)
  is not `session_settled` (no live, queued, scheduled or async wake-up).
- `src/session/turn-recovery.ts:623-690`: for a clearly classified
  mid-stream failure after text-only output, OMP can retain that partial
  answer in session context and schedule a bounded continuation. It
  declines this path for tool calls/images and for explicit aborts.
- `src/session/agent-session.ts:1053-1062`: external `agent_end`
  publication is gated against still-admitted prompts.

These are **static implementation observations**, not proof that a
specific old RoAgent failure passed through any one of these OMP paths.

## Minimal system model / invariant

RoAgent Studio Chat starts a new read-only, no-network, no-approval
Codex app-server thread for each turn; it persists its own Chat turn and
text deltas. Unlike OMP, it does not own a persistent multi-tool session,
queued steer/follow-ups, or background async jobs. Adding OMP's
`session_settled` state machine to it would create unsupported authority.

Invariant: only the matching Codex `turn/completed` with a completed
status confirms terminal success; partial streamed text never does.
After an uncertain outcome, no automatic request retransmission is
allowed. An explicit operator may request a new continuation using
previously persisted partial text. Runtime Task state and all credentials
remain owned by their existing systems.

## Implemented changes

1. `src/roagent/chat_providers.py`:
   - Codex stdout reader now tolerates invalid JSON lines and drains later
     valid RPC frames, following OMP's fail-isolated line parser behavior.
   - Replaced an unconditional fixed 120-second post-`turn/start` deadline
     with a 180-second *idle* deadline that advances on progress from the
     selected thread/turn, plus a 900-second total safety cap.
   - A producer/consumer reader-finished barrier reports end of stdout
     promptly instead of silently abandoning the reader with no sentinel.
     Queued frames are processed before EOF is classified UNKNOWN.
   - Slow initialize/thread/start RPC replies still receive their full
     independently bounded time; short queue checks are retried, not
     mistaken for the whole RPC timeout.
   - No auto replay, relaxed terminal validation, sandbox permission
     expansion, model switching or billing changes.

2. `frontend/src/chat-recovery.ts`:
   - Builds a bounded, reviewable **new** user prompt from a saved
     UNKNOWN turn's original question and partial response.
   - Does not send it, persist a new turn or touch runtime execution.
     Length caps remain below the 12,000-character backend user input
     limit, with explicit truncation warnings.

3. `frontend/src/components/studio-chat.tsx` and
   `frontend/src/studio-chat.css`:
   - UNKNOWN turns with nonempty saved partial text expose
     `从部分回复生成续写草稿（不会自动发送）`.
   - Disabled when another draft or an active turn is present.
     Clicking fills the local composer; **Send remains a separate
     explicit user action**. UI still explains UNKNOWN vs COMPLETED.

The existing OMP Provider route is not silently re-enabled. No new
persistent OMP/Codex process or authorization path is created.

## RED → GREEN evidence / acceptance

Before the reader repair:
- Malformed line followed by a valid `turn/completed` left the
  Codex thread waiting and failed a two-second test deadline.
- Tests constructing activity-aware deadlines failed because the
  corresponding API did not exist.
- A delayed 350ms handshake failed because a short queue poll
  was treated as whole initialization failure.

After the targeted changes:
- `tests/test_codex_cli_lifecycle.py`: malformed line recovery,
  padded long streaming with progress, bounded silence/UNKNOWN without
  retransmission, delayed handshake, and existing stop/identity/final-item
  checks pass using a fake Codex app-server. Zero paid calls.
- `frontend/tests/chat-recovery.test.mjs`: only UNKNOWN + nonempty
  text yields a bounded draft, never a side effect.
- Full `uv run pytest -q`: 361 passed, one dependency deprecation warning.
- Full `npm --prefix frontend test`: 67 passed.
- `npm --prefix frontend run build`: TypeScript + Vite PASS.
- `uv run ruff check ...`, `git diff --check`: PASS.
- Isolated Electron `ROAGENT_QA_CONTINUE_DRAFT=1`:
  disposable SQLite UNKNOWN turn remained UNKNOWN after clicking the
  continuation button; a reviewable draft appeared, no new model turn
  or Runtime Core event occurred, test Electron origin closed.
  Screenshot: D:/Tools/roagent-ui-preview/
  roagent-electron-chat-work-evidence/R01-codex-unknown-continuation-draft.png

## Evidence boundaries and next transition

This is a tested local code fix, not a proven resolution of the two
real ~70–80-second UNKNOWN turns. Their exact failure mechanism remains
unknown without a scoped live repeat observation. The OMP recovery
behavior is adopted only where the two products have the same invariant;
a generic automatic retry of uncertain remote effects is deliberately
NOT copied. The currently running desktop host must be separately
rechecked before any restart: building new files does not load new
Python code into an existing process.

## Live desktop activation preflight (same day)

The existing `scripts/restart_roagent_work_safely.ps1` was executed
WITHOUT `-Apply`. It refused with `Existing Work/Chat/Task sessions
are present; refusing restart.` This is its protective policy,
not evidence that the current model is busy or that the patch failed.
There was no forced stop, history deletion, auto resend, process
replacement, or unapproved paid model call.

The Python backend loaded in the existing Electron process is therefore
still the PRE-patch instance. The updated `frontend/dist` is built,
but do not assume any already-open renderer reloaded its assets. This
feature has passed an isolated real Electron QA with disposable Chat
SQLite state, not the user's live work.

First unresolved transition: after the user has saved or cleared any
unsent Chat draft, explicitly closes and reopens RoAgent (preserving its
SQLite history), verify the new Python process and desktop bundle, then
let the user run one consented, real longer Chat task to compare terminal
confirmation against the prior UNKNOWN cases. If there are currently
running tasks or terminals, let them finish first; never force-stop them.
