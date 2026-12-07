# RoAgent Chat Agent + Authentication Architecture V1

Date: 2026-10-12, PC2. Status: initial architectural rationale; active implementation and route-first precedence are specified in CHAT_API_ROUTING_V1.md. The API Chat route, local secret storage and synthetic end-to-end tests are implemented; real paid provider and Codex ChatGPT inference remain unverified.

## Goal

RoAgent Studio Chat = real agent-powered, streamed, durable conversations for a selected
Project + Worktree. Chat is NOT a fake terminal, nor must it create a Runtime ActionTask
to answer an ordinary question. Explicit code/work execution stays in Work.

User-selected priority order:
1. API Key + explicit Base URL / protocol / model (default). Can use OpenAI or compatible routes.
2. Existing locally ChatGPT-authenticated Codex app-server (optional, not modifying global Codex login).
3. Independent Sign in with ChatGPT (OSS OAuth/PKCE) deferred; not needed for the initial BYOK product.

## Actual PC2 evidence

- E:/roagent: branch feat/mission-control-bilingual-v2 with existing dirty state.
  Studio Chat currently has disabled Send; Work has real local Windows PTY.
- C:/Users/Administrator/Documents/gagent-desktop: real MIT-licensed GAgent
  repository, main branch with its own dirty changes. Never reset or import
  active GAgent user settings, secrets, conversation database or memory store.
- GAgent reusable backend contracts:
  backend/core/protocol/agent.py (AgentBackend),
  backend/core/protocol/events.py (AgentOutputEvent),
  backend/core/protocol/channel.py (QueueOutputChannel),
  backend/core/agent_loop.py,
  backend/core/context/session_store.py.
  Current backend/core/api/app.py ReactApiRuntime has ONE active_run,
  returning 409 when another run is already active. Cannot simply attach
  this singleton FastAPI service as a multi-conversation RoAgent Chat backend.
- PC2 Codex CLI 0.160.1: logged in via ChatGPT. A native Codex app-server
  child process was actually launched with stdio. JSON-RPC initialize
  returned success; account/read returned a present logged-in account.
  No model turn was started. No tokens, account identities or secrets were
  extracted, saved or printed. Test process was terminated.

## Ownership invariant / composition gate

- RoAgent owns conversation_id, turn_id, idempotency_key, selected Chat Agent
  profile, provider binding, per-conversation event_seq, durable history and
  UI resume. Existing Runtime ManagedAgent / ACTIVE status is not itself a
  Chat Provider: an explicit Chat Agent profile binding is required.
- Codex app-server or GAgent per-session worker owns its own external thread,
  active turn, tool processing and external model connection.
- Auth manager owns token storage, account identity and allowed scopes.
- RoAgent Runtime Core remains sole writer/acceptor for ActionTask,
  Worktree ResourceClaim and Task SUCCEEDED. Chat selection of a worktree is
  read-only context, not a right to edit or claim a Git checkout.
- Preserve differences among process started, provider initialized,
  logged-in account present, model entitlement, inference succeeded and
  Task completed. None implies all the others.

Counterexample: a browser loses connection after starting a turn, then retries.
A naive bridge launches two concurrent provider turns. The local backend must
persist pending/unknown turn identity before provider send, reconcile external
state, and replay event_seq rather than duplicate an uncertain send.

## Execution adapter contract

RoAgent Chat UI
  -> RoAgent Conversation API (SQLite events, replayable SSE)
  -> AgentProvider (implementations below)

A. CodexAppServerProvider (first):
  Start installed Codex app-server as isolated local stdio child. Do NOT
  scrape browser cookies or export Codex CLI auth.json. Follow documented
  initialize/initialized; thread/start; turn/start; event deltas;
  turn/completed, checking final status. Persist external thread/turn IDs.
  Use a validated read-only sandbox and explicit tool approval policy for
  ordinary Chat. User-initiated code writing becomes explicit Work action.
  Actual model/plan entitlement remains unverified until a successful turn.

B. GAgentProvider (second):
  Reuse typed AgentBackend and AgentOutputEvent conceptual contracts (MIT),
  mapping status/chunk/turn/done/stopped/error to RoAgent ChatEvent.
  Wrap a per-conversation or bounded worker backend; do NOT mount the
  singleton GAgent ReactApiRuntime or share its mutable global session state.
  API-compatible providers can reuse GAgent's event/tool architecture.

C. OpenAIResponsesProvider (separate):
  Standard OPENAI_API_KEY account and billing; no implicit ChatGPT subscription
  entitlement. Choose and display a distinct auth mode for each conversation.

## OpenAI non-API-key authorization

First use the current CLI sign-in inside a local Codex app-server process:
it was actually observed to initialize and recognize a logged-in account.
This is the smallest path to the first working RoAgent Chat turn.

For independent app sign-in: official Sign in with ChatGPT OSS authorization.
Use stable ext_agent_host_id, random state/nonce/PKCE S256, system browser,
auth.openai.com authorize URL, localhost callback bound to 127.0.0.1 with
/auth/callback exact path, initial dynamic_agent_client registration,
store the ISSUED client_id, validate ID token issuer/audience/signature/JWKS,
nonce and identity, and verify granted chatgpt.tokens.use.direct scope.
Store per-account refresh tokens with Windows protected credentials and
explicit account selection; user must approve browser consent.
Identity-only login does NOT grant ChatGPT-plan inference.
Do not use undocumented browser ChatGPT endpoints or copy CLI bearer tokens.
Official preview Responses route uses store=false and stream=true, plus explicit
history in input and constrained tool/parameter support.

Up-to-date documentation:
- https://developers.openai.com/siwc/token-sharing-open-source/sign-in
- https://developers.openai.com/siwc/token-sharing-open-source/codex-app-server
- https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations
- https://developers.openai.com/blog/codex-as-a-platform

## Minimal next acceptance (NOT YET IMPLEMENTED)

1. Read-only account/provider status from local server (no tokens disclosed).
2. Durable Conversation / Turn / ChatEvent tables and API with monotone event_seq
   and idempotent send.
3. Codex app-server real streamed Chat turn in read-only mode, with user approval
   and accurate failure/cancel/unknown semantics.
4. Browser reload during a turn resumes by sequence without duplicate send.
5. GAgent event adapter; test two simultaneous conversations independently.
6. Add official ChatGPT OAuth as a separate explicit browser authorization flow.
   Keep API Key mode independent.

No production code or OAuth credentials changed by this investigation.
