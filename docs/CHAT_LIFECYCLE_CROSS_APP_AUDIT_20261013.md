# RoAgent Chat lifecycle: cross-app evidence and contracts (PC2, 2026-10-13)

## Goal, sources and limits

The user wants a real Chat login, reply, stop and recovery loop that does not alter Runtime ActionTask or ResourceClaim. This is a targeted repair of the existing E:/roagent feat/mission-control-bilingual-v2 dirty checkout, not a second task scheduler or an automatic source-tree reset.

Verified local inputs:

| Reference | Verified source | Transferable fact |
| --- | --- | --- |
| Orca | E:/DevRuntime/orca-sub-src HEAD 9336bca0: src/main/daemon/daemon-session-attachments.ts; session-termination-controller.ts; daemon-pty-checkpoint-persistence.ts | Session attachment, physical process termination and durable checkpoint are separate concerns. Termination is claimed before async cleanup. An acknowledged signal is not proof of physical exit. |
| Codex | PC2 installed UWP OpenAI.Codex 26.1007.2314.0; CLI app-server --help and bounded script scripts/probe_codex_appserver_contract.py verified account/read reports ChatGPT login, model/list returns 7 model identifiers, and thread/start returns an ephemeral Thread ID with readOnly/networkAccess=false and approvalPolicy=never, without starting a model Turn | A documented subprocess protocol can own a session independently of the GUI and login state. No claim about proprietary Codex Desktop internals is implied. |
| Claude Desktop | PC2 Electron bundle app-2.16120.0 exists. REA inspect-artifact and analyze-javascript-application both returned artifact_integrity_mismatch in an unpacked native binding. | The current bundle is not an authoritative complete lifecycle reconstruction. No proprietary recovery assumptions, code or font files were copied. |
| OMP | Locally installed OMP 18.8.9: RPC commands get_login_providers, login, get_available_models, set_model, prompt, set_auto_retry, abort; bounded REA evidence in D:/Tools/claude-style-study/REA_OMP_AUTH_RPC_SCOPED_20261013.json | OMP is the credential and inference authority. RoAgent stores no OMP token; authenticated=True is a credential-source observation, not inference success. |

## Composition gate

System outcome: user can send exactly one ordinary Chat Turn, stop its owned child, reload the UI and recover the authoritative result without affecting Runtime Tasks, other CLI processes or another conversation.

Ownership: SQLite ChatRuntime owns Conversation, Turn status, immutable request ID and event_seq. OMP RPC owns the physical inference Turn. UI owns only selection and input. Runtime Core alone owns ActionTask and Worktree claim.

Illegal combined state: a browser says Cancelled after the backend only acknowledged an abort request, while the underlying model is still running. Other counterexamples: a late model result overwrites an UNKNOWN recorded during shutdown, or a stale history request paints conversation A after the user selected B.

## Turn state machine

    QUEUED -> RUNNING -> COMPLETED | FAILED | UNKNOWN
       |         |
       |         +-> CANCELLING -> CANCELLED | COMPLETED | FAILED | UNKNOWN
       +------------> CANCELLING -> CANCELLED (only if not dispatched)

- Stop request is persisted as CANCELLING, never assumed final.
- Before dispatch, a stop can be conclusively CANCELLED.
- After dispatch, only the owning OMP agent_end with stopReason=aborted proves cancelled.
- A terminal successful answer can beat a late stop request; that is COMPLETED.
- Unconfirmed request, transport loss, process shutdown or bounded abort timeout is UNKNOWN; it cannot be automatically retried.
- Database transitions and event receipts are fenced. A terminal status cannot be overwritten by late work.
- App closure first records UNKNOWN for unresolved turns and then closes only the subprocesses owned by that API instance.
- Chat stop never edits Runtime Tasks, worktrees, installed user CLI login state, or unrelated Orca/Claude/Codex processes.
- Stale history responses are fenced by selected conversation identity and monotonic request sequence.
- Poll active conversations at about 650 ms, idle conversations at about 12 seconds.

## Verification and remaining limits

- PC2 complete Python suite: 303 passing on 2026-10-13.
- Frontend: TypeScript/Vite build and 44 tests passed.
- Synthetic browser test ROAGENT_QA_SYNTHETIC_STOP=1 node scripts/qa_studio_omp.cjs passed: send -> in progress -> Stop -> cancelled -> reload -> same history; mobile 390px no overflow, no Runtime Task events.
- Real OMP RPC read-only startup/close checked that the owned subprocess exits and second close is idempotent.
- Earlier real OMP DeepSeek Flash inference returned an upstream connection failure. RoAgent displays a safe terminal error and disables OMP automatic retries. A successful real paid inference and a fresh OAuth browser callback remain unverified; do not call the product complete on those dimensions.
- RoAgent terminals still have API-process lifetime. Multi-client attach/reattach across daemon death requires a separate owner redesign and is intentionally not implied by this Chat fix.

2026-10-13 additional discriminator: an isolated OMP RPC child using a clearly invalid test key reached the DeepSeek API and returned an observed HTTP 401 terminal error, proving the basic OMP transport route was reachable without model inference billing. A separate read-only OMP account inventory returned zero stored DeepSeek accounts; the host environment exposes the variable name DEEPSEEK_API_KEY (its value was never inspected). Thus the real DeepSeek auth observation is consistent with an environment credential source, but its prior generic connection error is not enough to conclude the key is invalid. Do not change or copy that environment value automatically.

Next discriminator: obtain explicit user approval for a controlled provider credential refresh or safe live inference once network and entitlements are available. The full new-account OAuth browser callback still requires user consent.

## 2026-10-13 Codex CLI migration follow-up

Decision: retain independent API-key mode, make Codex CLI the active subscription-backed Chat option, pause OMP in the user interface and preserve its historical SQLite records. No third-party login or token was copied.

### Codex CLI evidence

- Locally installed CLI 0.162.1 has an observed ChatGPT login. App Server real calls initialize, account/read, model/list and ephemeral thread/start succeeded with sandbox readOnly, networkAccess false and approvalPolicy never.
- Current CLI protocol typings were generated to D:/Tools/roagent-ui-preview/codex-appserver-contract-20261013 (not distributed). TurnInterruptParams needs the exact threadId and turnId; TurnStatus distinguishes completed/interrupted/failed/inProgress. The authenticated account does not guarantee successful inference.
- One real gpt-5.6-luna Turn waited 120s with no definitive terminal and correctly yielded UNKNOWN. Unauthenticated connectivity probes to chatgpt.com and api.openai.com both timed out on PC2. Further paid retries were not made.
- Each Codex Chat Turn owns one ephemeral App Server child, uses an explicit model in thread/start, and does not store the ephemeral remote thread ID as a durable resume pointer. The RoAgent SQLite record stores the chosen Codex model and bounded local history.
- Stop triggers turn/interrupt only on the owned (threadId, turnId). Its ACK alone cannot settle CANCELLED. Only the matching terminal interrupted status may do so; a completed race may settle COMPLETED and a missing terminal remains UNKNOWN.
- Text deltas are scoped to the matching thread/turn and reconciled with final item/completed content. A non-prefix mismatch becomes UNKNOWN, never false COMPLETED.

### Three local applications: bounded reverse-engineering evidence

| Reference | Evidence on PC2 | Inference boundary |
| --- | --- | --- |
| Claude Desktop | app-2.16120.0/app.asar digest 8bcea5e3..., four isolated JS slices analyzed with REA graph digest 85b8d9f1...; 11 window candidates, 8 dynamic IPC candidates, 2 utility process candidates | Whole ASAR has 6 mismatched unpacked artifact hashes. Static IPC pairing and runtime semantics are unproven. No source/font assets were copied into the product. |
| Codex Desktop | UWP OpenAI.Codex 26.1007.2314.0; four isolated JS slices REA graph digest e46eb058...; 5 window candidates, 17 dynamic IPC candidates | Dynamic channels unresolved; the current native CLI-generated App Server contract plus real RPC responses are the authority for integration. |
| Orca | E:/DevRuntime/orca-sub-src HEAD 9336bca0, daemon-session-attachments.ts, session-termination-controller.ts and daemon-pty-checkpoint-persistence.ts inspected | Client detach, process physical exit, checkpoint and UI reattach are separately owned. RoAgent does not claim it implemented full daemon/PTY reattach. |

### Defect-to-fix ledger

| RoAgent defect | Required invariant | Implemented change |
| --- | --- | --- |
| Ignored selected Codex model | Conversation permanently binds a model | Codex catalog endpoint, selector, SQLite binding, thread/start model assertion |
| Persisted ephemeral provider thread as apparent resume pointer | Ephemeral thread ID is not a durable capability | Stop storing temporary Codex thread IDs; bounded local history remains authoritative |
| Stop button without Codex RPC handshake | Request to stop != terminal stop | turn/interrupt with verified terminal status; race and unknown preserved |
| Unscoped deltas or incomplete final text | Reply must be from exact Turn and consistent with final item | Thread/turn filtering, final text prefix reconciliation |
| Unbounded or silent failed run | Failed or uncertain external state cannot be reported completed | Safe error codes, UNKNOWN and bounded cleanup, no automatic replay |
| Browser reload acceptance used stale DOM | Fresh navigation plus paintable restored DOM required | CDP timeOrigin transition, document readiness and screenshot verification |
| OMP still selected for model chat | Unconfirmed provider cannot be silently used | Legacy OMP UI paused; Codex active; API Key unchanged |

Acceptance: real Codex account/model/thread discovery passed; isolated Codex JSONL tests passed; Chromium synthetic Codex Send/Stop/Reload verified and Runtime Task ledger remained untouched. Successful paid Codex inference and a fresh OAuth login callback are not yet verified because PC2 network access is blocked or requires user interaction. Full process reattach after API daemon death remains a separate architecture change.

