# Codex authentication / proxy route: PC2 real acceptance (2026-10-13)

## Outcome and boundary

RoAgent's Codex App Server can now use the Windows user's configured **local HTTP proxy**, without re-login, credential copying or global environment mutation. This applies only to subprocesses created by RoAgent (account detection/login, model inference, and the Codex Work PTY preset). It does not silently modify a separate standalone Codex CLI process.

## Root-cause evidence (Windows PC2)

- Native `codex login status` returned "Logged in using ChatGPT"; native App Server `account/read` reported `type=chatgpt`; `model/list` returned seven models. Stored credential recognition was not the failure.
- HKCU WinINET proxy enabled; configured loopback proxy `127.0.0.1:7897` was listening. No HTTPS_PROXY/HTTP_PROXY variables were present in the existing CLI process environment.
- Earlier direct OpenAI requests timed out. The same requests through the existing loopback proxy reached auth.openai.com (302), chatgpt.com (200), and api.openai.com/v1/models (401 without credentials).
- A Windows curl diagnostic to api.openai.com initially returned CRYPT_E_REVOCATION_OFFLINE; **only that diagnostic** skipped revocation checking and reached 401. No certificate verification changes were applied to Codex or RoAgent.

## Minimal architecture fix

`src/roagent/codex_network.py` reads only `ProxyEnable` and `ProxyServer` from the current-user Windows Internet Settings. It parses **only validated loopback HTTP endpoints**, does not read passwords, and respects any explicitly configured HTTP_PROXY/HTTPS_PROXY/ALL_PROXY. The immutable parent environment remains untouched.

It passes HTTP_PROXY and HTTPS_PROXY and local NO_PROXY bypasses to owned Codex child environments only:

- `src/roagent/codex_auth.py`: all native App Server account/login/catalog calls.
- `src/roagent/chat_providers.py`: the actual Codex inference App Server child.
- `src/roagent/local_terminal.py`: only the explicitly created Codex terminal preset. Ordinary PowerShell and Claude presets inherit their original environment.

The Windows proxy setting remains the user-selected upstream source of truth; RoAgent does not maintain a second proxy registry.

## Actual model acceptance

1. The real `CodexChatProvider` made one read-only inference request to `gpt-5.6-luna` via the existing ChatGPT login and proxy. Result contained `ROAGENT_CODEX_PROXY_OK`: **completed, 7 deltas, about 19 seconds, owned child exited**.
2. In a real Electron 44.7.0 window using an isolated RoAgent SQLite/profile, the real Codex CLI replied to `ROAGENT_ELECTRON_CODEX_OK`: **terminal completed, nine text deltas, about 10 seconds**, durable Chat history matched, and browser reload restored the actual answer. No Runtime Task ledger mutation; Electron's owned local listener closed.
3. Post-fix suite: **329 Python tests passed**, **56 frontend tests passed**, TypeScript/Vite build and Ruff checks passed.

### Invariants and limits

- Discovering a stored ChatGPT login is not equivalent to valid inference: the live model's terminal completion and text are the success gate.
- No user token or auth.json file is read/copied; no automatic OAuth or global proxy change occurs.
- When the Windows proxy is removed or changed, future owned Codex children read the current WinINET value at launch. A non-loopback proxy is deliberately not inferred; explicit environment settings remain the supported override.
- Fresh OAuth browser authorization for a new account remains a separate, untested flow; this fixes the existing account's network route and verifies it can infer successfully.
- Standalone Codex opened outside RoAgent may still require its own process-level proxy environment.
