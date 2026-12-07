# Codex model-selection reverse check and RoAgent API Chat parity (2026-10-17)

## Product goal and strict boundary

Allow the user to choose and change models in a single RoAgent API Chat, or explicitly opt into a transparent automatic model preflight. Keep only one API key/route, workspace, SSE and Sub flow. No extra Codex/OMP CLI provider or hidden paid retry. The same accepted turn has ONE immutable model identity, inherited by all its Sub workers.

## Actual Codex evidence

PC2 installed Codex CLI 0.162.1. The installed App Server JSON schema contains:
- ModelListParams: cursor, limit, includeHidden
- Model: id, displayName, description, hidden, isDefault, defaultReasoningEffort, supportedReasoningEfforts and other UI hints
- ThreadStartParams.model and TurnStartParams.model: supported model choice both when starting a session and per accepted turn

REA completed a static analysis of the local npm Codex JS entry directory. Evidence ID:
ev_15b234cba4002b17e1130d47ac47ecc762b60174de0e410afd9cff2aa227113a
Artifact SHA256:
5e92a3537b39cafa7735fc8333e95b37b0e761ce4acc6e0264504c214946b3ea

Scope warning: the npm JavaScript wrapper launches a native Rust runtime. The REA evidence does not cover or prove the Rust model lifecycle; the App Server protocol is independent contract evidence, not a receipt of a paid live Codex model switch. The Codex login/catalog cannot be reused as an official OpenAI API Key authorization or pricing list.

## Implemented in RoAgent

1. Reuse the owner-key-protected, single-request, read-only GET /studio/chat/connection-check with up to 80 syntactically safe conversation-model candidates actually observed through the saved API Key's official /models response. Ignore embedding, speech and image IDs. The response is still no-inference and cannot prove model tool support or billing capacity.
2. A compact model picker next to Sub in Chat: explicit model selection, and opt-in Auto. Before sending, show the resolved exact model. Settings continue to own API URL/protocol/Key. No engine list returns.
3. Auto is a disclosed local preflight rule. Normal prompts use the configured API default; user-enabled Sub, long requests or explicitly complex architecture/research terms choose gpt-5.6-terra only if it appears in that account's retrieved list, else default. No automatic retries, no price/performance claims and no auto escalation in the middle of a turn.
4. SQLite owns chat_turns.model_id per accepted turn. Historical rows remain untouched. ChatRuntime.send atomically binds model, text, scope and Sub authorization to request_id; an idempotency conflict with a changed model is rejected. API base URL and protocol remain fixed for the conversation, but model may differ across accepted turns in the SAME conversation; the API Key+route snapshot is captured before execution and only the selected model is overlaid. All workers inherit that model; stop/reconnect do not redispatch.
5. SSE streaming stores the model ID in the durable user receipt, readback and frontend snapshot; switching to another existing conversation restores its latest saved model. Pending/unconfirmed sends lock switching. Old non-API providers have no new authority.

## Tests and evidence

- 10 focused Python model-switch tests including source→HTTP guard, two different model turns in same conversation, immutable idempotency, invalid model rejection, other-provider fencing and changed-route rejection; PASS.
- 3 frontend model routing tests covering explicit choice, Auto, catalog fallback and unlisted-model warnings; PASS.
- Isolated real Electron + FastAPI + HTTP fixture: model A fetched real Windows volume metadata; without changing conversation switched to model B for two independently executed child contexts reading limited D/E directories; injected frontend network loss and recovered; reloaded page to verify last model persistence; opted into Auto and saved the resulting turn model; cancellation caused no re-send. Fixture received separate actual HTTP model values for parent and children. Evidence images A03b-api-model-switched-same-chat.png and A04b-api-auto-model-preview.png in D:/Tools/roagent-ui-preview/roagent-electron-chat-work-evidence/. The model service was scripted, NOT a paid or autonomous real model.
- Python whole suite 469 passed (one pre-existing Starlette deprecation warning), frontend whole suite and TypeScript/Vite production build PASS. Scoped Ruff, Node syntax and git diff --check PASS.
- Read-only Key/catalog probe reported connected, key_accepted=true, model_listed=true; user-facing inference still NOT confirmed by that and prior real model errors remain valid.

## Follow-up limits

This is not a faithful copy of Codex's entire model manager: API /models cannot supply reasoning/cost/capability metadata equivalent to Codex's own Model schema. No autonomous model capability ranking, multi-model benchmarking, cross-provider credential reuse or automatic failover was invented. Any future cost-oriented routing requires authorized model prices and real performance evidence. Preserve this dirty worktree; do not reset, rebase or auto-merge.
