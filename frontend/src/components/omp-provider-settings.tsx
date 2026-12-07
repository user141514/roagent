import { useCallback, useEffect, useState } from "react";
import { Check, ExternalLink, KeyRound, Link2, LoaderCircle, RefreshCcw, X } from "lucide-react";
import { StudioConfirmDialog } from "./studio-dialog";

export type OmpProvider = {
  id: string; name: string; available: boolean; authenticated: boolean;
};
export type OmpAuth = {
  installed: boolean; reachable: boolean; providers: OmpProvider[];
  observed_at: string; reason: string | null;
};
export type OmpModel = { provider: string; id: string };
export type OmpModelCatalog = {
  current: OmpModel | null;
  models: OmpModel[];
  truncated: boolean;
  observed_at: string;
};
export function ompModelKey(model: OmpModel): string {
  return model.provider + "/" + model.id;
}

export type OmpLogin = {
  status: "idle" | "pending" | "completed" | "failed" | "expired" | "cancelled";
  provider_id: string | null; started_at: string | null; reason: string | null;
  authorization_url: string | null; input_title: string | null;
};

async function checked<T>(request: Response | Promise<Response>): Promise<T> {
  const response = await request;
  if (!response.ok) {
    const body: { detail?: string } = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : "HTTP " + response.status);
  }
  return response.json() as Promise<T>;
}

export function useOmpAuth(token: string, enabled: boolean) {
  const [ompAuth, setOmpAuth] = useState<OmpAuth | null>(null);
  const [ompError, setOmpError] = useState("");
  const refreshOmp = useCallback(async () => {
    if (!token || !enabled) return;
    try {
      const result = await checked<OmpAuth>(await fetch("/studio/chat/auth/omp", {
        headers: { "X-RoAgent-Terminal-Key": token },
      }));
      setOmpAuth(result);
      setOmpError("");
    } catch {
      setOmpAuth(null);
      setOmpError("无法从 OMP RPC 读取 Provider 状态");
    }
  }, [token, enabled]);
  useEffect(() => {
    if (!enabled) { setOmpAuth(null); return; }
    void refreshOmp();
  }, [enabled, refreshOmp]);
  return { ompAuth, ompError, refreshOmp };
}

export function useOmpModels(token: string, enabled: boolean) {
  const [ompModels, setOmpModels] = useState<OmpModelCatalog | null>(null);
  const [ompModelsError, setOmpModelsError] = useState("");
  const refreshOmpModels = useCallback(async () => {
    if (!token || !enabled) return;
    try {
      const result = await checked<OmpModelCatalog>(fetch("/studio/chat/auth/omp/models", {
        headers: { "X-RoAgent-Terminal-Key": token },
      }));
      setOmpModels(result);
      setOmpModelsError("");
    } catch {
      setOmpModels(null);
      setOmpModelsError("OMP 模型清单暂时无法读取");
    }
  }, [token, enabled]);
  useEffect(() => {
    if (!enabled) { setOmpModels(null); return; }
    void refreshOmpModels();
  }, [enabled, refreshOmpModels]);
  return { ompModels, ompModelsError, refreshOmpModels };
}

export function OmpProviderSettings({
  token, auth, authError, refreshAuth, models, modelsError,
  selectedModel, onModelSelected, modelSelectionDisabled, refreshModels,
}: {
  token: string; auth: OmpAuth | null; authError: string;
  refreshAuth: () => Promise<void>;
  models: OmpModelCatalog | null; modelsError: string;
  selectedModel: string; onModelSelected: (value: string) => void;
  modelSelectionDisabled: boolean;
  refreshModels: () => Promise<void>;
}) {
  const [selected, setSelected] = useState("openai-codex");
  const [login, setLogin] = useState<OmpLogin | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [code, setCode] = useState("");
  const [confirmRelogin, setConfirmRelogin] = useState(false);
  const providers = auth?.providers ?? [];
  const available = providers.filter((item) => item.available);
  const authorized = available.filter((item) => item.authenticated);
  const options = [...authorized, ...available.filter((item) => !item.authenticated)];
  const authorizedIds = new Set(authorized.map((item) => item.id));
  const modelOptions = (models?.models ?? [])
    .filter((item) => authorizedIds.has(item.provider));

  useEffect(() => {
    if (!options.some((item) => item.id === selected) && options.length) {
      setSelected(options[0].id);
    }
  }, [auth, selected]);

  useEffect(() => {
    if (!token) return;
    let abandoned = false;
    void checked<OmpLogin>(fetch("/studio/chat/auth/omp/login", {
      headers: { "X-RoAgent-Terminal-Key": token },
    })).then((state) => { if (!abandoned) setLogin(state); })
      .catch(() => { if (!abandoned) setNotice("无法恢复 OMP 登录状态"); });
    return () => { abandoned = true; };
  }, [token]);

  useEffect(() => {
    if (login?.status !== "pending" || !token) return;
    let abandoned = false;
    const id = window.setInterval(() => {
      void checked<OmpLogin>(fetch("/studio/chat/auth/omp/login", {
        headers: { "X-RoAgent-Terminal-Key": token },
      })).then((state) => {
        if (abandoned) return;
        setLogin(state);
        if (state.status === "completed") {
          setNotice("OMP 已确认 Provider 凭据可用；当前模型仍需实际推理验证。");
          void refreshAuth();
          void refreshModels();
        }
        if (state.status === "failed" || state.status === "expired") {
          setNotice(state.reason || "授权没有完成，可重新操作");
        }
      }).catch(() => {
        if (!abandoned) setNotice("登录状态无法读取，请检查 OMP RPC");
      });
    }, 1400);
    return () => { abandoned = true; window.clearInterval(id); };
  }, [login?.status, token, refreshAuth, refreshModels]);

  const action = async (url: string, payload?: object) => {
    if (!token || busy) return;
    setBusy(true); setNotice("");
    try {
      const state = await checked<OmpLogin>(await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-RoAgent-Terminal-Key": token },
        body: payload ? JSON.stringify(payload) : undefined,
      }));
      setLogin(state);
      if (url.endsWith("/code")) setCode("");
      if (url.endsWith("/cancel")) {
        setNotice("已停止等待本次 OMP 登录；将重新检测真实认证状态，没有操作原有账户的登出。");
        await refreshAuth();
        await refreshModels();
      }
      if (state.status === "completed") {
        await refreshAuth();
        await refreshModels();
      }
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "OMP 登录操作失败");
    } finally { setBusy(false); }
  };

  const active = available.find((item) => item.id === selected);
  return (
    <div className="studio-auth-provider-card" aria-label="OMP CLI 登录管理">
      {confirmRelogin ? (
        <StudioConfirmDialog title="重新授权 OMP Provider"
          description="此 Provider 已有凭据来源。再次登录可能更换 OMP 使用的账户，并影响其他正在使用该账户的会话。"
          confirmLabel="继续授权"
          onCancel={() => setConfirmRelogin(false)}
          onConfirm={() => {
            setConfirmRelogin(false);
            void action("/studio/chat/auth/omp/login", { provider_id: selected });
          }} />
      ) : null}
      <div className="studio-auth-heading">
        <Link2 size={16} aria-hidden="true" />
        <div>
          <strong>OMP CLI · Provider 登录</strong>
          <small>RoAgent 提供界面；OMP 执行 OAuth、保存凭据与刷新模型清单。</small>
        </div>
      </div>
      <div className="studio-auth-status">
        <span className="studio-auth-dot" />
        <strong>{!auth ? "正在读取本机 OMP 状态" :
          !auth.installed ? "OMP 未安装" :
            !auth.reachable ? "OMP RPC 无法连接" :
              authorized.length + " 个 Provider 已发现凭据来源；尚未验证模型推理"}</strong>
        <button type="button" className="studio-chat-toolbar-button" title="重新读取 OMP Provider 状态"
          aria-label="刷新 OMP 认证状态" onClick={() => void refreshAuth()}>
          <RefreshCcw size={15} aria-hidden="true" />
        </button>
      </div>
      {authError || auth?.reason ? <small className="studio-auth-note" role="status">
        {authError || auth?.reason}
      </small> : null}
      <label>
        选择登录 Provider
        <select aria-label="OMP 登录 Provider" value={selected} disabled={!available.length || busy ||
          login?.status === "pending"} onChange={(e) => setSelected(e.target.value)}>
          {options.map((item) => (
            <option key={item.id} value={item.id}>
              {item.name} ({item.id}){item.authenticated ? " · 有凭据来源" : ""}
            </option>
          ))}
        </select>
      </label>
      {active ? <small className="studio-auth-note">
        {active.authenticated ? "OMP 已发现此 Provider 的凭据来源（也可能是环境变量）；是否有效仍需真实请求验证。重新授权可能改变 OMP 使用的账户。" :
          "登录将由 OMP 打开该 Provider 的原生授权流程。"}
      </small> : null}
      <div className="studio-chat-settings-buttons">
        <button type="button" disabled={!active || busy || login?.status === "pending"}
          onClick={() => {
            if (active?.authenticated) setConfirmRelogin(true);
            else void action("/studio/chat/auth/omp/login", { provider_id: selected });
          }}>
          {busy ? <LoaderCircle size={14} aria-hidden="true" /> : <KeyRound size={14} aria-hidden="true" />}
          {active?.authenticated ? "重新授权" : "使用 OMP 登录"}
        </button>
        {login?.status === "pending" ? (
          <button type="button" disabled={busy} className="studio-chat-key-delete"
            onClick={() => void action("/studio/chat/auth/omp/cancel")}>
            <X size={14} aria-hidden="true" /> 取消登录
          </button>
        ) : null}
      </div>
      {login?.status === "pending" && login.authorization_url ? (
        <a className="studio-auth-link" href={login.authorization_url}
          target="_blank" rel="noreferrer noopener">
          在浏览器完成 {login.provider_id} 授权 <ExternalLink size={14} aria-hidden="true" />
        </a>
      ) : null}
      {login?.status === "pending" && login.input_title ? (
        <div className="studio-omp-code">
          <label>{login.input_title}
            <input aria-label="OMP 授权码" value={code} type="password"
              autoComplete="off" spellCheck={false} onChange={(e) => setCode(e.target.value)} />
          </label>
          <button type="button" disabled={!code.trim() || busy}
            onClick={() => void action("/studio/chat/auth/omp/code", { value: code })}>
            <Check size={14} aria-hidden="true" /> 提交授权码
          </button>
        </div>
      ) : null}
      {login?.status === "pending" && !login.authorization_url && !login.input_title ? (
        <small className="studio-auth-note" role="status">正在等待 OMP 生成授权链接……</small>
      ) : null}
      <label>
        Chat 模型（仅影响 RoAgent 的新对话）
        <select aria-label="OMP Chat 模型" value={selectedModel}
          disabled={modelOptions.length === 0 || login?.status === "pending" || modelSelectionDisabled}
          onChange={(event) => onModelSelected(event.target.value)}>
          {!selectedModel && <option value="">请选择模型</option>}
          {modelOptions.map((item) => (
            <option key={ompModelKey(item)} value={ompModelKey(item)}>
              {item.provider} / {item.id}
            </option>
          ))}
        </select>
      </label>
      <div className="studio-chat-settings-buttons">
        <button type="button" className="studio-chat-key-delete"
          onClick={() => void refreshModels()} disabled={!auth?.reachable}>
          <RefreshCcw size={14} aria-hidden="true" /> 刷新模型
        </button>
        <small>{models?.current ? "OMP 当前默认：" + ompModelKey(models.current) :
          modelsError || "正在读取 OMP 模型清单"}</small>
      </div>
      {models?.truncated ? <small className="studio-auth-note">模型列表仅展示前 300 项。</small> : null}
      {notice ? <small className="studio-auth-note" role="status">{notice}</small> : null}
      <small className="studio-auth-note">
        RoAgent 不复制 OMP 账号凭据。Native Chat 禁用模型工具、扩展和技能；其会话记录由 OMP 保存到每个对话的独立目录。
        普通 API 路由仍使用 RoAgent 单独配置的 API Key。
      </small>
    </div>
  );
}
