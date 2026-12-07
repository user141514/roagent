import { useCallback, useEffect, useRef, useState } from "react";
import { Bot, Check, ExternalLink, KeyRound, Link2, LoaderCircle, RefreshCcw, Trash2, X } from "lucide-react";
import { OmpProviderSettings, type OmpAuth, type OmpModelCatalog } from "./omp-provider-settings";
import { StudioConfirmDialog } from "./studio-dialog";

export type ChatMode = "codex" | "openai_api" | "omp_cli" | "omp_native" | "native_agent";
export type ChatConfig = {
  // Absent on an old, still-running Python backend. Not a login flag.
  omp_native_protocol_version?: number;
  native_chat_protocol_version?: number;
  model: string;
  base_url: string;
  api_protocol: "responses" | "chat_completions" | "anthropic_messages";
  api_key_configured: boolean;
  api_key_source: string;
  api_key_persistence_supported: boolean;
  codex_installed: boolean;
};
type CodexAccount = {
  installed: boolean;
  status: "logged_in" | "not_logged_in" | "unknown" | "unavailable";
  auth_mode: "chatgpt" | "api_key" | "none" | "unknown";
  observed_at: string; reason: string | null;
};
type LoginState = {
  status: "idle" | "pending" | "completed" | "failed" | "expired" | "cancelled";
  started_at: string | null; reason: string | null;
};
export type ChatProviderAuth = {
  codex: CodexAccount; login: LoginState;
  api_key_configured: boolean; api_key_source: string; api_model: string;
};

async function checked<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const data: { detail?: string } = await response.json().catch(() => ({}));
    throw new Error(typeof data.detail === "string" ? data.detail : "HTTP " + response.status);
  }
  return response.json() as Promise<T>;
}

export function useProviderAuth(accessKey: string, enabled = true) {
  const [auth, setAuth] = useState<ChatProviderAuth | null>(null);
  const authRetryCount = useRef(0);
  const [authError, setAuthError] = useState("");
  const refreshAuth = useCallback(async (force = false) => {
    if (!accessKey || !enabled) return;
    try {
      const data = await checked<ChatProviderAuth>(await fetch(
        "/studio/chat/auth" + (force ? "?refresh=true" : ""),
        { headers: { "X-RoAgent-Terminal-Key": accessKey } },
      ));
      setAuth(data);
      setAuthError("");
    } catch {
      setAuth(null);
      setAuthError("认证状态无法验证，请检查本机服务");
    }
  }, [accessKey, enabled]);
  useEffect(() => { authRetryCount.current = 0; }, [accessKey, enabled]);
  useEffect(() => { void refreshAuth(); }, [refreshAuth]);
  useEffect(() => {
    if (!enabled || !accessKey || auth?.codex.status === "logged_in" ||
        auth?.codex.status === "not_logged_in") return;
    // Read-only bounded recovery when the local Codex account query loses its
    // first response. Never trigger OAuth or a paid model request.
    const retry = window.setInterval(() => {
      if (authRetryCount.current >= 3) {
        window.clearInterval(retry);
        return;
      }
      authRetryCount.current += 1;
      void refreshAuth(true);
    }, 9000);
    return () => window.clearInterval(retry);
  }, [accessKey, enabled, auth?.codex.status, refreshAuth]);
  return { auth, authError, refreshAuth };
}

export type CodexModel = {
  id: string; display_name: string; is_default: boolean;
};
export type CodexModelCatalog = {
  models: CodexModel[]; observed_at: string; truncated: boolean;
};

export function useCodexModels(token: string, enabled = true) {
  const [models, setModels] = useState<CodexModelCatalog | null>(null);
  const modelRetryCount = useRef(0);
  const [modelError, setModelError] = useState("");
  const refreshModels = useCallback(async () => {
    if (!token || !enabled) return;
    try {
      const result = await checked<CodexModelCatalog>(await fetch(
        "/studio/chat/auth/codex/models",
        { headers: { "X-RoAgent-Terminal-Key": token } },
      ));
      setModels(result);
      setModelError("");
    } catch {
      setModels(null);
      setModelError("Codex CLI 模型清单暂时不可用");
    }
  }, [token, enabled]);
  useEffect(() => { modelRetryCount.current = 0; }, [token, enabled]);
  useEffect(() => {
    if (!enabled) { setModels(null); return; }
    void refreshModels();
  }, [enabled, refreshModels]);
  useEffect(() => {
    if (!enabled || !token || models?.models.length) return;
    const retry = window.setInterval(() => {
      if (modelRetryCount.current >= 3) {
        window.clearInterval(retry);
        return;
      }
      modelRetryCount.current += 1;
      void refreshModels();
    }, 11000);
    return () => window.clearInterval(retry);
  }, [enabled, token, models?.models.length, refreshModels]);
  return { codexModels: models, codexModelsError: modelError, refreshCodexModels: refreshModels };
}

function codexStateLabel(account: CodexAccount | undefined): string {
  if (!account) return "正在检查";
  if (account.status === "unavailable") return "未安装";
  if (account.status === "unknown") return "状态未知";
  if (account.status === "not_logged_in") return "未登录";
  return account.auth_mode === "chatgpt" ? "已通过 ChatGPT 登录" : "当前 CLI 使用 API Key";
}

export function ChatProviderSettings({
  token, selected, config, auth, authError, refreshAuth,
  ompAuth, ompError, refreshOmp,
  codexModels, codexModelsError, refreshCodexModels, selectedCodexModel,
  onCodexModelSelected, codexModelSelectionDisabled,
  ompModels, ompModelsError, refreshOmpModels, selectedOmpModel,
  onOmpModelSelected, ompModelSelectionDisabled,
  onConfigUpdated, onClose,
}: {
  token: string; selected: ChatMode; config: ChatConfig | null;
  auth: ChatProviderAuth | null; authError: string;
  refreshAuth: (force?: boolean) => Promise<void>;
  ompAuth: OmpAuth | null; ompError: string; refreshOmp: () => Promise<void>;
  codexModels: CodexModelCatalog | null; codexModelsError: string;
  refreshCodexModels: () => Promise<void>; selectedCodexModel: string;
  onCodexModelSelected: (value: string) => void; codexModelSelectionDisabled: boolean;
  ompModels: OmpModelCatalog | null; ompModelsError: string;
  refreshOmpModels: () => Promise<void>; selectedOmpModel: string;
  onOmpModelSelected: (model: string) => void; ompModelSelectionDisabled: boolean;
  onConfigUpdated: (config: ChatConfig) => void; onClose: () => void;
}) {
  const [model, setModel] = useState(config?.model ?? "gpt-5.6");
  const [baseUrl, setBaseUrl] = useState(config?.base_url ?? "https://api.openai.com/v1");
  const [protocol, setProtocol] = useState<"responses" | "chat_completions" | "anthropic_messages">(
    config?.api_protocol ?? "responses",
  );
  const [key, setKey] = useState("");
  const [saving, setSaving] = useState(false);
  const [authBusy, setAuthBusy] = useState(false);
  const [login, setLogin] = useState<LoginState | null>(null);
  const [authUrl, setAuthUrl] = useState("");
  const [notice, setNotice] = useState("");
  const [confirmAction, setConfirmAction] = useState<"relogin" | "clear_key" | null>(null);
  const [pane, setPane] = useState<"codex" | "api" | "omp">(
    selected === "openai_api" ? "api" : (selected === "omp_native" || selected === "native_agent") ? "omp" : "codex",
  );
  const dialog = useRef<HTMLDialogElement>(null);
  const scrollViewport = useRef<HTMLDivElement>(null);
  useEffect(() => { if (scrollViewport.current) scrollViewport.current.scrollTop = 0; }, [pane]);
  useEffect(() => {
    const target = dialog.current;
    if (!target) return;
    target.showModal();
    return () => { if (target.open) target.close(); };
  }, []);
  const paneTitle = pane === "codex" ? "Codex" : pane === "omp" ? (selected === "native_agent" ? "原生模型账户" : "OMP Native") : "API";
  const loginState = login ?? auth?.login ?? null;

  useEffect(() => { if (config?.model) setModel(config.model); }, [config?.model]);
  useEffect(() => { if (config?.base_url) setBaseUrl(config.base_url); }, [config?.base_url]);
  useEffect(() => { if (config?.api_protocol) setProtocol(config.api_protocol); }, [config?.api_protocol]);

  useEffect(() => {
    if (loginState?.status !== "pending" || !token) return;
    let cancelled = false;
    const checkLogin = async () => {
      try {
        const result = await checked<LoginState>(await fetch(
          "/studio/chat/auth/codex/login", { headers: { "X-RoAgent-Terminal-Key": token } },
        ));
        if (cancelled) return;
        setLogin(result);
        if (result.status === "completed") {
          setAuthUrl("");
          setNotice("ChatGPT 登录已完成。");
          await refreshAuth(true);
        } else if (result.status === "failed" || result.status === "expired") {
          setAuthUrl("");
          setNotice("授权没有完成，可以重新发起登录。");
        }
      } catch {
        if (!cancelled) setNotice("暂时无法检查授权状态，请重试。");
      }
    };
    const handle = window.setInterval(() => { void checkLogin(); }, 1500);
    return () => { cancelled = true; window.clearInterval(handle); };
  }, [loginState?.status, token, refreshAuth]);

  async function startLogin() {
    if (!token || authBusy) return;
    setAuthBusy(true);
    setNotice("");
    try {
      const response = await checked<LoginState & { authorization_url: string }>(
        await fetch("/studio/chat/auth/codex/login", {
          method: "POST", headers: { "X-RoAgent-Terminal-Key": token },
        }),
      );
      const parsed = new URL(response.authorization_url);
      if (
        parsed.protocol !== "https:" ||
        !["auth.openai.com", "chatgpt.com", "auth.chatgpt.com", "login.openai.com"]
          .includes(parsed.hostname)
      ) throw new Error("不受信任的认证链接");
      setLogin(response);
      setAuthUrl(parsed.toString());
      setNotice("请点击下方官方链接，在浏览器中完成授权。");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "登录启动失败");
    } finally { setAuthBusy(false); }
  }

  async function cancelLogin() {
    if (!token || authBusy) return;
    setAuthBusy(true);
    try {
      const result = await checked<LoginState>(await fetch(
        "/studio/chat/auth/codex/cancel", {
          method: "POST", headers: { "X-RoAgent-Terminal-Key": token },
        },
      ));
      setLogin(result);
      setAuthUrl("");
      setNotice("已取消本次登录操作；原有 Codex 账户没有被登出。");
      await refreshAuth(true);
    } catch {
      setNotice("无法取消登录，请稍后重新检查。");
    } finally { setAuthBusy(false); }
  }

  async function saveApi(clear = false) {
    if (!token || saving) return;
    setSaving(true);
    setNotice("");
    try {
      const updated = await checked<ChatConfig>(await fetch("/studio/chat/config", {
        method: "PATCH",
        headers: { "Content-Type": "application/json", "X-RoAgent-Terminal-Key": token },
        body: JSON.stringify({
          model: model.trim() || config?.model,
          base_url: baseUrl.trim(),
          api_protocol: protocol,
          ...(clear ? { clear_api_key: true }
            : key.trim() ? { api_key: key.trim() } : {}),
        }),
      }));
      onConfigUpdated(updated);
      setKey("");
      setModel(updated.model);
      setBaseUrl(updated.base_url);
      setProtocol(updated.api_protocol);
      setNotice(clear ? "已清除本机保存的密钥。" : "API 设置已保存在本机。");
      await refreshAuth(true);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "保存 API 设置失败");
    } finally { setSaving(false); }
  }

  return (
    <dialog ref={dialog} className="studio-provider-dialog" aria-label="Chat 模型与账户设置"
      onCancel={(event) => { event.preventDefault(); onClose(); }}>
      <div className="studio-provider-layout">
        <aside className="studio-provider-sidebar">
          <div className="studio-settings-brand">
            <span className="studio-settings-brand-symbol"><Bot size={17} aria-hidden="true" /></span>
            <div><strong>模型与账户</strong></div>
          </div>
          <nav aria-label="模型设置分类" className="studio-provider-nav">
            {([
              ["codex", "Codex", Link2],
              ["api", "API Key", KeyRound],
              ...(selected === "omp_native" || selected === "native_agent" ? [["omp", selected === "native_agent" ? "原生模型" : "OMP Native", Bot] as const] : []),
            ] as const).map(([id, title, Icon]) => (
              <button type="button" key={id}
                aria-current={pane === id ? "page" : undefined}
                className={pane === id ? "selected" : ""}
                onClick={() => setPane(id)}>
                <Icon size={16} strokeWidth={1.65} aria-hidden="true" />
                <span>{title}</span>
              </button>
            ))}
          </nav>
        </aside>
        <main className="studio-provider-main">
      {confirmAction ? (
        <StudioConfirmDialog
          title={confirmAction === "relogin" ? "切换 Codex 登录账户" : "清除本机 API Key"}
          description={confirmAction === "relogin"
            ? "重新授权可能切换本机 Codex CLI 使用的 ChatGPT 账户，并影响其他正在使用该账户的会话。"
            : "确认清除当前 Windows 用户加密保存的 API Key？此操作不会登出 Codex CLI。"}
          confirmLabel={confirmAction === "relogin" ? "开始重新授权" : "确认清除"}
          destructive={confirmAction === "clear_key"}
          onCancel={() => setConfirmAction(null)}
          onConfirm={() => {
            const action = confirmAction;
            setConfirmAction(null);
            if (action === "relogin") void startLogin();
            else void saveApi(true);
          }}
        />
      ) : null}
          <header className="studio-provider-page-header studio-chat-settings-title">
            <div>
              <span className="studio-provider-overline">模型与账户</span>
              <h2>{paneTitle}</h2>
            </div>
            <button type="button" className="studio-settings-dismiss"
              aria-label="关闭模型设置" onClick={onClose}>
              <X size={18} aria-hidden="true" />
            </button>
          </header>
          <div ref={scrollViewport} className="studio-provider-scroll-viewport"
            data-settings-scroll-viewport role="region"
            tabIndex={0} aria-label={pane === "codex" ? "Codex 设置内容" : pane === "omp" ? "OMP Native 设置内容" : "API 设置内容"}>
            <div className="studio-provider-scroll-inner">
      {pane === "codex" ? (
        <div className="studio-auth-provider-card">
          <div className="studio-auth-status">
            <span className={
              auth?.codex.status === "logged_in" && auth.codex.auth_mode === "chatgpt"
                ? "studio-auth-dot ready" : "studio-auth-dot"
            } />
            <strong>{codexStateLabel(auth?.codex)}</strong>
            <button type="button" className="studio-chat-toolbar-button"
              aria-label="刷新 ChatGPT 登录状态" title="刷新登录状态"
              onClick={() => void refreshAuth(true)}>
              <RefreshCcw size={14} aria-hidden="true" />
            </button>
          </div>
          <div className="studio-chat-settings-buttons">
            <button type="button" disabled={authBusy || loginState?.status === "pending"}
              onClick={() => {
                if (auth?.codex.status === "logged_in") setConfirmAction("relogin");
                else void startLogin();
              }}>
              {authBusy ? <LoaderCircle size={14} aria-hidden="true" />
                : <ExternalLink size={14} aria-hidden="true" />}
              {auth?.codex.status === "logged_in" ? "切换账户" : "登录"}
            </button>
            {loginState?.status === "pending" ? (
              <button type="button" className="studio-chat-key-delete"
                onClick={() => void cancelLogin()}>取消授权</button>
            ) : null}
          </div>
          {authUrl && loginState?.status === "pending" ? (
            <a className="studio-auth-link" href={authUrl} target="_blank" rel="noreferrer noopener">
              打开授权页面 <ExternalLink size={14} aria-hidden="true" />
            </a>
          ) : null}
          {loginState?.status === "pending" ? (
            <small role="status" className="studio-auth-note">等待授权…</small>
          ) : null}
          <div className="studio-provider-section-divider" aria-hidden="true" />
          <label>
            模型
            <select aria-label="Codex Chat 模型" value={selectedCodexModel}
              disabled={codexModelSelectionDisabled || !codexModels?.models.length}
              onChange={(event) => onCodexModelSelected(event.target.value)}>
              {!selectedCodexModel ? <option value="">请选择模型</option> : null}
              {(codexModels?.models ?? []).map((item) => (
                <option key={item.id} value={item.id}>
                  {item.display_name}{item.is_default ? " · 默认" : ""}
                </option>
              ))}
            </select>
          </label>
          <div className="studio-chat-settings-buttons">
            <button type="button" onClick={() => void refreshCodexModels()}>
              <RefreshCcw size={14} aria-hidden="true" /> 刷新模型
            </button>
            {codexModelsError ? <small role="status">{codexModelsError}</small> : null}
          </div>
        </div>
      ) : pane === "omp" ? (
        <OmpProviderSettings
          token={token} auth={ompAuth} authError={ompError}
          refreshAuth={refreshOmp} models={ompModels} modelsError={ompModelsError}
          selectedModel={selectedOmpModel} onModelSelected={onOmpModelSelected}
          modelSelectionDisabled={ompModelSelectionDisabled}
          refreshModels={refreshOmpModels}
        />
      ) : (
        <div className="studio-auth-provider-card">

          <div className="studio-auth-status">
            <span className="studio-auth-dot" />
            <strong>{config?.api_key_configured
              ? config.api_key_source === "environment"
                ? "已发现环境变量 Key" : "本机已保存 Key"
              : "未配置 API Key"}</strong>
          </div>

          <label>
            模型
            <input aria-label="Chat API 模型" value={model}
              onChange={(event) => setModel(event.target.value)} placeholder="gpt-5.6" />
          </label>
          <label>
            <span><KeyRound size={14} aria-hidden="true" /> API Key</span>
            <input aria-label="Chat API Key" type="password" autoComplete="off"
              spellCheck={false} value={key} onChange={(event) => setKey(event.target.value)}
              placeholder={config?.api_key_configured ? "已配置 · 留空不修改" : "sk-..."} />
          </label>
          <details className="studio-provider-detail">
            <summary>高级连接选项</summary>
          <div className="studio-chat-route-presets">
            <button type="button" aria-label="选择官方 OpenAI 路由"
              onClick={() => {
                setBaseUrl("https://api.openai.com/v1");
                setProtocol("responses");
                setModel("gpt-5.6");
              }}>
              OpenAI
            </button>
            <button type="button" aria-label="选择 DeepSeek Anthropic 路由"
              onClick={() => {
                setBaseUrl("https://api.deepseek.com/anthropic");
                setProtocol("anthropic_messages");
                setModel("deepseek-flash");
              }}>
              DeepSeek · Claude 协议
            </button>
          </div>
          <label>
            API Base URL
            <input aria-label="Chat API 路由地址" value={baseUrl}
              onChange={(event) => setBaseUrl(event.target.value)}
              autoComplete="off" spellCheck={false}
              placeholder="https://api.openai.com/v1" />
          </label>
          <label>
            接口协议
            <select aria-label="Chat API 协议" value={protocol}
              onChange={(event) =>
                setProtocol(event.target.value as "responses" | "chat_completions" | "anthropic_messages")}>
              <option value="responses">Responses API（OpenAI 官方）</option>
              <option value="chat_completions">Chat Completions（兼容网关）</option>
              <option value="anthropic_messages">Anthropic Messages（Claude Code / DeepSeek）</option>
            </select>
          </label>

          </details>
        </div>
      )}
            </div>
          </div>
          {(pane === "api" || notice || (pane === "codex" && authError)) ? (
          <footer className="studio-provider-footer">
            {notice || (pane === "codex" && authError) ? (
              <div className="studio-provider-footer-status" role="status">
                {notice || authError}
              </div>
            ) : <span className="studio-provider-footer-spacer" aria-hidden="true" />}
            {pane === "api" ? (
              <div className="studio-chat-settings-buttons studio-provider-footer-actions">
                {config?.api_key_source === "windows_dpapi" ? (
                  <button type="button" className="studio-chat-key-delete"
                    disabled={saving} onClick={() => setConfirmAction("clear_key")}>
                    <Trash2 size={14} aria-hidden="true" /> 清除 Key
                  </button>
                ) : null}
                <button type="button" className="studio-provider-save"
                  disabled={saving} onClick={() => void saveApi()}>
                  <Check size={14} aria-hidden="true" /> {saving ? "保存中…" : "保存"}
                </button>
              </div>
            ) : null}
          </footer>
          ) : null}
        </main>
      </div>
    </dialog>
  );
}
