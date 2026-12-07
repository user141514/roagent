# RoAgent + DeepSeek Harness — OpenAI network egress diagnosis (2026-10-18)

## Outcome and scope

The objective was to determine whether both local applications failing to use GPT/OpenAI API share a network-routing problem. The accepted minimum proof is **the exact installed clients' proxy resolution and a TLS-verified, no-key OpenAI `GET /v1/models` request**. An unauthenticated HTTP 401 proves reachability of the HTTP authentication boundary; it does **not** prove model entitlement, billing, or successful inference.

All probes in this investigation used **no API key, no POST /responses or POST /chat/completions, no model calls, no Chat resend**. The existing RoAgent Chat/Sub/Work acceptance was not replayed. Existing Git dirty state and the possibly user-owned Work terminal were preserved.

## PC2 live observations

- RoAgent root `E:/roagent`; existing branch `feat/mission-control-bilingual-v2`, HEAD `5975a5db550e016000f80015b6b428528aea30c8`; exactly one registered Git worktree. This checkout was already dirty, and no reset/stash/rebase/clean/push was used.
- Clash Verge and verge-mihomo were running; local HTTP proxy `127.0.0.1:7897` was listening.
- Windows **WinINET** proxy: enabled, server `127.0.0.1:7897`. WinHTTP: direct. The invoking process's `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, `NO_PROXY` and `NODE_USE_ENV_PROXY`: unset. Windows User/Machine scopes also had no HTTP/HTTPS/ALL/NO proxy environment variables.
- Running DeepSeek Harness installed at `C:/Users/Administrator/AppData/Local/Programs/DeepSeek Harness/`, version `0.2.1-rc.2` (file product version `0.2.1.0`). Its main Electron process PID `12656` was started by `explorer.exe`.
- DSH home was `C:/Users/Administrator/.dsh`. Its `.env` was absent before this intervention. The desktop profile directory also had no `.env`. The private `.credentials.yaml` was **not opened or copied**.
- RoAgent normal Electron PID `26956`, Python backend direct child PID `82844`, live Chat v2 / Work v1. A new PowerShell terminal `term_3b4600f0d3be46bd84044a2e6e3eb143` was already running in RoAgent and is potentially user-owned. **Never close or send input to it as part of network diagnosis.** IDs and ports are observation-time values only.

## No-key transport comparison

| Target and route | Observed |
|---|---|
| `api.openai.com/v1/models`, direct with Windows curl `--noproxy '*'` | TCP connection timeout, `curl` exit 28 |
| OpenAI via `127.0.0.1:7897`, Windows curl/Schannel | `CRYPT_E_REVOCATION_OFFLINE`, exit 35 (client certificate-revocation lookup failed) |
| OpenAI via explicit HTTP proxy, Python httpx with certifi | **HTTP 401** |
| OpenAI via explicit HTTP proxy, Python httpx with Windows SSL context | **HTTP 401** |
| OpenAI via explicit proxy, Python urllib | **HTTP 401** |
| Raw HTTP CONNECT to OpenAI via 7897 | **HTTP 200 Connection established** |
| Raw TLS after CONNECT with Python SSL | **TLS 1.3 established** |
| `api.deepseek.com/models`, direct | **HTTP 401** |
| `api.deepseek.com/models`, proxied | **HTTP 401** |

The decisive evidence: the proxy works, and its OpenAI HTTPS TLS handshake can validate successfully. The Windows-curl Schannel revocation failure must not be misreported as a generic Clash proxy outage. No TLS verification was disabled in any application.

## Actual reverse-engineered DSH ownership chain

All source was read **in place**, with Electron's built-in ASAR virtual filesystem in a separate Node-mode inspection process. No installed files were extracted or modified.

1. `resources/app.asar/package.json`: Desktop shell `@deepseek-ai/dsh-desktop` `0.2.1-rc.2`.
2. `resources/app.asar/lib/main.js`: the Electron DesktopHostProcess creates a Node-mode child and inherits its launch environment; on Windows, the desktop login-shell environment helper simply keeps the parent environment.
3. `resources/app.asar/dsh/node_modules/@deepseek-ai/dsh-desktop-host/lib/index.js`: `loadLayeredEnv('dsh')` supplies the environment to `runProfile(...)`.
4. `@deepseek-ai/dsh-app-boot/lib/index.js`: `loadLayeredEnv` combines process, launch-project and `$DSH_HOME/.env` (process precedence); user-home proxy variables are allowed. It does not query Windows WinINET.
5. `@deepseek-ai/dsh/lib/profile-boot-C14i-8IN.js`: `runProfile` actually invokes `installProxyFromEnvironment(options.environment,...)` before loading the profile.
6. `@deepseek-ai/dsh-http-proxy/lib/index.js`: with absent proxy env, policy is **DIRECT**; when `HTTPS_PROXY` is available, it creates an undici `ProxyAgent`/global dispatcher for HTTPS. Loopback remains direct. Its bundled README explicitly says it **does not detect Windows OS proxy settings**.

An isolated invocation of the **installed DSH proxy module** (not a reimplementation) proved:
- empty environment → `DIRECT` route → OpenAI `fetch` timed out;
- `HTTPS_PROXY=http://127.0.0.1:7897` → `PROXIED` route → OpenAI `fetch` returned **HTTP 401**.

This is a confirmed DSH network-policy mismatch for OpenAI access in a launch environment lacking exported proxy variables.

## Minimal persistent DSH-only correction and verification

Created exactly one new file (the path was absent before writing):

`C:/Users/Administrator/.dsh/.env`

Contents:

```dotenv
# DeepSeek Harness outbound HTTPS proxy (applied on next DSH start).
# No API keys or TLS verification overrides are stored here.
HTTPS_PROXY=http://127.0.0.1:7897
# Keep the previously working DeepSeek API route direct.
NO_PROXY=api.deepseek.com
```

No API credentials, `NODE_TLS_REJECT_UNAUTHORIZED=0`, SOCKS URLs, WinINET changes, global environment changes, or new applications. The existing DeepSeek Harness instance was **not killed or restarted**.

Independent post-write test used the **actual installed** DSH `loadLayeredEnv('dsh', $DSH_HOME/profiles/desktop)` and `installProxyFromEnvironment`, then a TLS-verified `fetch('https://api.openai.com/v1/models')`:

```text
PERSISTED_DSH_ENV_RECOGNIZED true
INSTALLED_ROUTE PROXIED
UNAUTHENTICATED_OPENAI_MODELS_HTTP 401
```

A second route-isolation pass showed that an `HTTPS_PROXY` alone would also send the previously working DeepSeek API through Clash. The minimal corrective `NO_PROXY=api.deepseek.com` preserves that known working direct route, while DSH's own loopback bypass remains active.

**Reusable read-only regression:** `scripts/probe_installed_dsh_proxy.cjs`, run with **the exact installed DeepSeek Harness Electron executable in Node-only mode**, not a second visible desktop, using `--network --sdk`. It loads the installed DSH `0.2.1-rc.2` package, its actual `loadLayeredEnv`, its own undici dispatcher, and the OpenAI SDK `7.19.0` bundled with DSH. Test setup uses an intentionally invalid synthetic key for a GET `/models` request and **never performs paid inference**.

Verified command from `E:/roagent` (PowerShell):

```powershell
$env:ELECTRON_RUN_AS_NODE = "1"
& "$env:LOCALAPPDATA/Programs/DeepSeek Harness/DeepSeek Harness.exe" `
  "E:/roagent/scripts/probe_installed_dsh_proxy.cjs" --network --sdk
```

Observed result:

```text
DSH_INSTALLED_EGRESS_CHECK=PASS
openai=proxy -> anonymous HTTP 401
deepseek=direct -> anonymous HTTP 401
127.0.0.1=direct
installed OpenAI SDK GET /models with invalid key -> HTTP 401
warnings=0
```

This additionally closes the concern that routing succeeds only under the *RoAgent* Electron/Node runtime or only for ordinary `fetch`. The real bundled OpenAI SDK's GET network path is working through DSH's installed proxy policy. It still does not prove that the running desktop process loaded the policy or that the user's real GPT model inference is authorized.

The running DSH process PID `12656` was started **before** the `.env` file change (the process timestamp check confirmed this). The now-running desktop is therefore **not proven to have loaded the fixed policy**. Only a future normal relaunch loads it. Do not restart automatically while active user work and unsent drafts remain unverified.

**Rollback if ever requested:** first re-read the exact file and confirm it still consists only of this documented new configuration, then remove it through an authorized, safe operation. Do not delete an altered user-owned file blindly.

## RoAgent comparison — no redundant patch

RoAgent `src/roagent/api_chat_model.py` already implements `windows_https_proxy()` and `model_api_proxy()` for WinINET fallback in the absence of environment proxy variables. Its `ApiChatModel._proxy` and read-only `check_api_connection` both use the same function.

An independent execution in the RoAgent Python environment resolved:

```text
ROAGENT_OPENAI_PROXY http://127.0.0.1:7897
ROAGENT_DEEPSEEK_PROXY http://127.0.0.1:7897
```

The existing `scripts/probe_api_tls.py` and actual httpx no-key tests prove RoAgent's selected OpenAI route can reach the authentication boundary without bypassing TLS checks. **Do not add another proxy resolver or turn on insecure TLS fallback.**

What remains unknown: the present RoAgent API config is for DeepSeek, not a verified currently accepted OpenAI GPT credential/model combination. Historical `GET /models` success does not prove `POST /responses` success, model entitlement, quota, or account billing. No paid GPT inference or credential transfer was attempted.

## 2026-10-18: Live timeout forensics after configuration

The user reported a further real DSH run failure: `Request timed out.` A fresh **read-only** inspection of the actual installed DSH and its persisted session log established:

- DSH main PID `12656` started at **2026-10-18 00:09:30 +08:00**. The last proxy configuration change was **2026-10-18 11:36:21 +08:00**. The same PID and its Desktop Host child remained active while the user saw the error. **No main-process restart occurred.** The process's policy had been installed at startup, before the new proxy file existed.
- Source file: latest `$DSH_HOME/sessions/**/session.v4.jsonl.zstd`. Read in memory using Python 3.14 `compression.zstd`. Only event kinds, retry timing, provider and error categories were extracted; no user messages, credentials or raw session content were exported.
- The latest real turn used provider `openai`, retried five times with `failure.code=TIMEOUT`, `failure.message='Request timed out.'`: at **11:54:44, 11:54:55, 11:55:07, 11:55:19 and 11:55:33 +08:00**. The final `turn/end` was error TIMEOUT. No upstream HTTP 401/403/429 was recorded for that turn; this alone does not prove where the transport timed out.
- A separate, older error was `Provider is not configured: openai-codex` (`PI_AI_ERROR`). This is a **different provider configuration problem** and must not be treated as the cause of the latest `openai` timeout.
- Three session projection files were checked for runtime metadata. None showed an open-turn marker, open step or pending tool calls at observation time. These persisted snapshots **do not prove the GUI has no unsent draft or active scheduled jobs**, nor do they authorize closing the app.
- The installed desktop main JS implements a graceful `before-quit` guard using its own `quitConfirmation.confirm()`. Its Windows system tray contains a localized `退出 DeepSeek Harness` command and may warn about running or scheduled tasks. Prefer this built-in quit flow, **not process killing or changing the config again**.
- The external no-key test of the installed DSH module and bundled OpenAI SDK still passed over 7897 with TLS verification: `HTTP 401` as expected. There is no evidence supporting TLS-disable, alternate ports, another proxy layer, or API-key replacement at this stage.

**Conclusion:** the latest failure is consistent with an **unrestarted old process using the direct policy**. It is not evidence that the corrected `$DSH_HOME/.env` failed when loaded by a newly started production DSH. Stop speculative patches. The first indispensable transition is a user-safe normal quit/relaunch, then **one** real GPT request with observation of actual status/error without automatic retry. If a new process still times out, investigate request target/SDK transport/timeout and actual proxy socket routing.

## Resume frontier

1. **Next decisive real-world action:** when the user is ready, check that the existing DSH window has no running agents or unsaved drafts, then **normally quit and relaunch** it so it reads the newly configured `$DSH_HOME/.env`. Do not force-kill the existing app. The current DSH backend listens on loopback, but its job service uses authenticated session-owned streaming, so a bare port check does not prove an idle user state.
2. Check a fresh GPT API action in DSH; distinguish a network/transport failure from a real provider HTTP auth/model/quota response. Avoid repeated paid requests or copying keys.
3. If GPT still fails, capture the actual transport error *category/status only* from the app's supported diagnostics. Investigate `endpoint/protocol/auth/model/entitlement` before modifying RoAgent.
4. Independently re-read the live RoAgent terminal and application ownership before any RoAgent restart, release, or new Work tests. The running PowerShell found here is not owned by this probe.
5. For future work consult `docs/ROAGENT_RESUME_CHECKPOINT_LATEST.md` for the previous verified Chat→Sub→Work acceptance. This report supersedes only its older network-diagnosis unknown, not the Runtime authority or task-status rules.
