# OMP-native Chat shell: evidence and implementation boundary (2026-10-16)

## Decision frontier

User proposal: stop reimplementing long-running model orchestration in RoAgent.
Reuse the locally installed OMP agent runtime behind a minimal RoAgent Chat
interface. This is a candidate architecture, **not yet enabled in production**.

The initial hypothesis is that putting session/process authority in OMP, while
using RoAgent only as UI and a read-only event projection, is simpler than
reproducing OMP's retry, session lifetime, tool gating and finish semantics.

## Verified facts

- Host PC2 installed OMP 18.8.9 (`@oh-my-pi/pi-coding-agent`).
- Existing RoAgent `OmpChatProvider` is intentionally paused in Studio Chat.
  Its legacy `OmpRpcSession` uses `--no-session`, creates one process per
  turn, and expects a fixed 120-second `agent_end` result. Merely re-enabling
  that route does not deliver the requested native OMP lifecycle.
- Installed OMP RPC protocol includes `open_session`, `get_state`, request-
  correlated `prompt_result`, and later `session_settled`. The OMP source
  says `open_session` requires session persistence and reopens the newest
  nonempty session in the provided directory.
- `scripts/probe_omp_rpc_auth.py` returned *read-only* authenticated-provider
  metadata for openai-codex, openai-codex-device and deepseek; the installed
  catalog exposed 35 models. This is NOT a successful inference receipt.
- The no-model `scripts/probe_omp_persistent_session.py` ran two separate
  local OMP RPC processes against one isolated temporary session directory:
  each `open_session` succeeded, `get_state.sessionFile` stayed inside the
  selected directory and no messages were sent. Both returned `resumed: false`
  as expected for **empty** sessions. This proves the RPC/persistence boundary,
  not actual restoration of a nonempty interrupted model turn.

## Implemented opt-in native Chat pilot

- `OmpRpcSession(session_dir=...)` optionally requests OMP-owned persistence
  via `--session-dir`, without `--no-session`. Existing auth and old OMP
  Chat remain ephemeral. A provided session path must be absolute.
- `OmpNativeChatProvider` uses `open_session` (saved model binding),
  `prompt` (one explicit user request), `prompt_result` (matching command ID),
  and `session_settled` (whole-session quiescence). It restores the final
  text only when there is evidence of a **new** assistant message, not merely
  the previously saved last message.
- Native OMP Chat keeps all model tools, extensions, skills and rules disabled
  and disables OMP automatic retries. Explicit abort needs authoritative
  prompt_result; unknown outcomes are never automatically resent.
- ChatRuntime creates a private, unique OMP session directory derived from the
  newly minted conversation ID and its own SQLite state root. It rejects
  a persisted directory altered to refer to another path. One conversation
  reuses OMP's persisted session across explicit turns; original Chat
  history and existing Codex/API modes remain unchanged.
- The frontend exposes a **manually selected** `OMP Native · 试验性 Chat`
  provider and uses existing OMP auth/model discovery. Its account pane is
  available only when that provider is selected. The legacy `OMP 历史`
  provider remains read-only. No provider is automatically switched.
- This v0 runs **one owned OMP child process per user turn** and closes it
  after terminal confirmation; the session **file**, not the process,
  persists across turns. This is deliberately not yet a permanent OMP daemon
  or proof of uninterrupted work after API process death.

No live paid model request was sent. The installed OMP read-only metadata
indicated authenticated provider sources, but this alone is not proof of
a successful inference.

## Proposed native Chat authority and invariants

- OMP owns the running agent, OMP session file, model turns, its queued work,
  and authoritative `prompt_result` and `session_settled`.
- RoAgent owns only project/chat selection, explicit user send/stop commands,
  and an evidence projection (Timeline / Facts / Graph). Never create an
  independent RoAgent execution state machine competing with OMP.
- One isolated persistent OMP session directory per Chat identity; do not
  open a different user's CLI workspace or automatically reuse a global
  session. The session owner should outlive a frontend reconnect.
- Chat starts with no model tools, extensions or skills; changing those
  capabilities needs a separate explicit user action and review.
- `prompt` acknowledgement only means accepted, not completed.
  `prompt_result` must correlate with the accepted request id;
  `session_settled` is an additional whole-session quiescence signal.
  A disconnect or missing result remains UNKNOWN. Never automatically
  resend an unknown prompt or double-execute tools.
- RoAgent's local Chat/Work terminal history should not retroactively mark
  OMP tasks successful. Native OMP evidence is the source of truth.
- OMP auth stays with OMP; RoAgent does not copy credentials or auth files.

## Verification and first unresolved transition

- `tests/test_omp_persistent_session.py` verifies optional persistent flags
  and the unchanged ephemeral default.
- `tests/test_omp_native_chat.py` exercises one exact prompt_result,
  conflicting/stale outcomes, no-text previous-answer reuse, delayed
  session_settled, explicit stop, idempotent HTTP conversation creation,
  path ownership fencing, and two turns on the same OMP-owned session path
  with a synthetic RPC. No paid requests.
- `ROAGENT_QA_OMP_NATIVE_UI=1 node scripts/qa_electron_chat_work.cjs`
  verified a real isolated Electron UI, local OMP model/account discovery,
  explicit manual mode selection, and unchanged Chat/Runtime event counts.
  Evidence screenshots `N01-omp-native-selected-no-send.png` and
  `N02-omp-native-models-no-inference.png` are under
  `D:/Tools/roagent-ui-preview/roagent-electron-chat-work-evidence/`.
- Final regression gates: `uv run pytest -q` **381 passed** (one
  existing Starlette deprecation warning); `npm --prefix frontend test`
  **67 passed**; `npm --prefix frontend run build` **passed**.
  Focused `ruff check`, `node --check`, and `git diff --check` passed.
- The existing Settings hierarchy passed separate isolated Electron
  acceptance after the OMP account page was added. No paid inference was
  started during any acceptance run.
- Live desktop safe-restart dry run returned
  `Existing Work/Chat/Task sessions are present; refusing restart.`
  This check deliberately protects persisted user state. No restart,
  force-close, session deletion or live provider switch was attempted.
  Source and isolated Electron success therefore do **not** mean the
  existing live desktop Python process loaded the new route.

**First unresolved transition:** activate a new RoAgent desktop process
safely (do not terminate an active user session), then the user manually
selects OMP Native and performs one real long Chat request. Compare actual
response completion and local provenance against a comparable Codex request.
No user data or prompt is sent automatically by these tests. If failure
persists, check whether the root cause is upstream transport or the
per-turn child-process lifetime before expanding into a long-lived OMP
daemon/pool.

Do NOT change the default Provider or claim GAgent/OMP is immune to
upstream connection failures without a real execution receipt.

## V1.1 — actual OMP prompt ACK failure, frontend/backend version drift

**User-visible symptom (PC2, 2026-10-16T15:51:41Z):** the user manually
selected `omp_native` with `openai-codex/gpt-5.6-terra` and sent a
message. Durable SQLite recorded one `FAILED/provider_failed` turn
after 0.9s with 0 received characters, while the UI still presented
OMP credentials as successfully recognized. Credentials in the OMP
catalog were real observations but were **not proof of inference**.

**Confirmed root cause:** OMP 18.8.9 sends a successful prompt acceptance
acknowledgment `{type:response, success:true}` that may contain NO
`data` at all. Our `OmpNativeChatProvider` incorrectly required
`data` to be a dict and raised `ProviderError(provider_failed)`
as soon as the ACK arrived. The real failure was reproduced under the
real RoAgent adapter in an isolated temporary OMP session:
`ACK success=True agentInvoked=None → provider_failed` in 0.83s.

**Repair:** successful ACK without data now counts as acceptance,
while an **explicit** `data.agentInvoked=false` still fails. It
still waits for the matching `prompt_result.status=completed`,
`sessionSettled=true`, and actual current assistant message before
returning success. UNKNOWN still does not trigger auto resend.
The real same-model adapter probe after repair returned 5 streamed
characters, `prompt_result=completed`, and
`sessionSettled=true` in 15.69s. One independent raw OMP probe also
completed in 6.38s. Each real probe was a single small disposable
model request; neither touched the user's existing conversation.

**Error receipt alignment:** structured OMP `httpStatus` is mapped to
safe Chat error codes (401/403 authentication, 429 rate limiting,
5xx/408 connection, invalid model/route), without saving raw upstream
error strings. The UI now derives a separate read-only status from
credential discovery, catalog selection and durable last-turn outcome:
credentials alone render a neutral *inference not yet verified* state;
a recorded failure overrides stale credential discovery.

**Runtime version safety:** `ChatConfigView` adds the read-only
`omp_native_protocol_version=2` marker. The frontend requires this
marker before enabling OMP Native Send. An older Python backend lacks
the marker and the UI instead says to save current work and restart
RoAgent. This addresses the case where the desktop web server serves
the latest frontend files while the Python owner still runs older
imported code.

**Final tests after this change:** 388 Python tests passed (one existing
Starlette deprecation warning), 72 frontend tests passed,
TypeScript/Vite build passed, Ruff and diff checks passed. Isolated
Electron QA with OMP Native account/model discovery and a synthetic
FAILED receipt passed, including a visible red failure indicator
and no accidental model dispatch. Evidence:
`N05-omp-native-realistic-failed-state.png`, under
`D:/Tools/roagent-ui-preview/roagent-electron-chat-work-evidence/`.

**Actual production owner / blocker:** the running RoAgent on PC2
(PID 67888, backend PID 35552, port 60169 at observation) did not
expose the new capability marker and still had 4 saved Chat
conversations (no live Work terminal and no active Runtime Task).
Its existing safety policy refuses automatic restarts whenever
saved Chat conversation records exist; we did not bypass this
because an unsent UI draft cannot be verified from the backend.
To activate the repair, save any unsent Chat text, normally exit
RoAgent, and restart it. Then independently verify the live
`omp_native_protocol_version=2` marker and send a user-approved
short prompt to confirm the user's own Chat pathway.
Do not rewrite previous FAILED results as completed.
