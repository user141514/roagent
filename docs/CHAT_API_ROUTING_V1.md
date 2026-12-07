# RoAgent Chat API Routing V2 — BYOK and Codex CLI

Original API routing date: 2026-10-12. Updated 2026-10-13 on PC2:
keep BYOK as an independent default, use Codex CLI as the active optional
ChatGPT-login backend, and pause OMP inference while preserving OMP archives.
See CHAT_LIFECYCLE_CROSS_APP_AUDIT_20261013.md for evidence and limits.

## Working product contract

Studio Chat exposes two active inference channels and one paused legacy archive:

1. **API Route (default)**: Configure Base URL, Protocol, Model and API Key.
   - responses -> POST {base_url}/responses, SSE response.output_text.delta,
     response.completed.
   - chat_completions -> POST {base_url}/chat/completions, SSE
     choices[*].delta.content, finish_reason.
   - anthropic_messages -> POST {base_url}/v1/messages, SSE
     content_block_delta.delta.text / message_stop. Uses x-api-key and
     anthropic-version headers instead of the OpenAI Bearer header.
     For the official DeepSeek Anthropic-compatible route only, ordinary Chat
     sets thinking.type=disabled to avoid wasting a small output budget on
     invisible reasoning. This is not imposed on other Anthropic providers.
   - Default route https://api.openai.com/v1, default protocol Responses.
   - Custom HTTPS-compatible gateways may be used with their own model IDs.
     Price and model availability belong to the selected gateway.
   - Route presets include official OpenAI and DeepSeek Anthropic Messages.
     A preset contains only public Base URL/protocol/model values, never a key.
   - One explicit active route, no hidden price-based provider switching.
   - Provider conversation context is bounded to 24,000 characters of recent
     history per request to reduce unintended repeat-token expenditure.
     Actual billed token count still depends on the model tokenizer.
2. **Codex CLI App Server (optional, active)**: Reads the installed CLI's
   account/read and model/list endpoints without copying tokens. Each new
   conversation pins a Codex Model ID; each turn creates an ephemeral readOnly
   app-server thread (approvalPolicy=never, networkAccess=false). The native
   turn/interrupt protocol handles an explicit Stop and waits for a matching
   terminal status. RoAgent saves local history, not temporary Codex Thread IDs.
   The account may be logged in while OpenAI network access is still unavailable.
3. **OMP legacy Chat (paused)**: Previous OMP source and SQLite history are kept
   for backward compatibility. No OMP login or model inference is dispatched
   from the current Studio Chat UI. No global OMP config is migrated or changed.

Changing an API route affects later turns; start a new conversation after
changing provider or model when preserving attribution matters.

## Security / public GitHub release

- A key saved through Studio is encrypted with current Windows user's DPAPI
  under %APPDATA%/RoAgent/openai-key.dpapi by default; API Base URL,
  protocol and model reside in %APPDATA%/RoAgent/chat-settings.json.
  ROAGENT_PRIVATE_STATE_DIR overrides this for isolated testing.
- Explicitly saved keys are **bound to their configured API Base URL**.
  Changing the route alone does not silently forward the old Key to a new
  service provider; the user must save that route with its own Key.
  Pre-existing keys without route metadata are bound to the default official
  OpenAI URL for safe backward compatibility.
- OPENAI_API_KEY is accepted for the official OpenAI route. For a custom
  gateway, environment credentials are allowed only when the user has also
  explicitly configured a matching OPENAI_BASE_URL. Saved same-route DPAPI
  credentials take priority.
- The API Key is never present in Git, Chat SQLite, model request JSON,
  browser localStorage, URL query parameters or GET settings responses.
  The key is sent only to the explicitly selected route: Bearer for
  Responses/Chat Completions; x-api-key for Anthropic Messages.
- Remote custom routes require HTTPS; local loopback supports HTTP for a
  self-hosted gateway. Credential-bearing URLs, query strings, fragments,
  unsafe paths and pre-appended endpoint paths are rejected.
- Bearer requests do not follow HTTP redirects. TLS validation is retained.
- The private Chat config endpoint requires local peer, same-origin checks
  and the ephemeral per-process access key. Never publish this endpoint
  through Tailscale Funnel or other public reverse proxies.
- No automatic paid probes. A valid-looking key and model name do NOT
  establish entitlement or cost.
- In OMP mode, provider-account detection and model discovery are **read-only**
  and are not evidence of successful inference. A browser-driven login is
  always an explicit action; a test must not silently switch OMP accounts.
- Provider errors are stored as safe codes, never raw upstream error messages.
  Transport loss after a possible send is UNKNOWN and must never auto-resend.

## Implementation

- src/roagent/chat_credentials.py: validate and save API route (nonsecret),
  encrypt key with DPAPI, support environment fallback.
- src/roagent/chat_providers.py: streaming adapter for Responses,
  Chat Completions and Anthropic Messages, denied redirect forwarding,
  optional Codex app-server.
- src/roagent/api.py: typed GET/PATCH config with no key return.
- frontend/src/components/chat-provider-settings.tsx: Base URL, protocol,
  model, API Key and optional Codex login.
- frontend/src/components/studio-chat.tsx: API Route is initial provider;
  Codex account and catalog probes only when Codex mode is chosen. OMP history
  remains readable without enabling new OMP model calls.
- tests/test_chat_routes.py: synthetic loopback server proving real HTTP
  streams, wrong-route/redirect rejection and route-bound credentials
  without paid calls.
- src/roagent/omp_rpc.py: paused compatibility module; OMP retains all
  credentials and no automatic migration is attempted.
- frontend/src/components/omp-provider-settings.tsx: retained legacy OMP UI
  source, not mounted in the active Codex mode. The Chat session restores
  selected backend and conversation history after reload.
- tests/test_omp_rpc.py, test_omp_api.py, test_omp_failure.py,
  test_omp_model_binding.py: legacy compatibility checks.
- tests/test_codex_auth.py, test_codex_cli_lifecycle.py,
  test_codex_model_binding.py and scripts/qa_studio_codex.cjs: active Codex
  account/model discovery, per-turn status, controlled stop, identity fencing,
  browser history recovery and screenshot verification without paid calls.

## Honest acceptance boundary

2026-10-12 real user-authorized verification: Claude Code settings.json
contains a DeepSeek Anthropic-format Base URL, configured model and credential.
The private credential was consumed ONLY in a disposable in-memory probe,
not copied into RoAgent, Git, screenshots or its private credential storage.
One direct Anthropic SSE request succeeded (HTTP 200) and one request via
RoAgent's new OpenAIChatProvider implementation returned real streamed text
(2 characters in approximately 1.32s). The first small-budget probe consumed
its output on thinking without text; a second used the documented
thinking.type=disabled option. The current official DeepSeek model name
deepseek-flash is used for the UI preset; an older alias in Claude settings
still worked for this probe.

Full RoAgent browser Chat configured with an actual user's API Key remains
a separate acceptance step; local SSE mock tests establish three transport
contracts but do not verify a future customer's credentials/model credits.
Real Codex ChatGPT inference remains unverified following a prior timeout.
A public GitHub release needs each user to configure their own API Key; the
application must never automatically copy tokens from other installed apps.

2026-10-13: Native OMP stop/shutdown handling now has explicit cancelling,
cancelled and unknown states. See CHAT_LIFECYCLE_CROSS_APP_AUDIT_20261013.md.
A provider marked authenticated by OMP may derive that from an ambient API
key rather than OAuth; this indicates credential source presence, not valid
inference. PC2 isolated OMP with a fake test key received HTTP 401, while
its existing environment-derived DeepSeek route previously failed to connect.
No existing secret was read or replaced.

