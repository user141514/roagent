import { useEffect, useMemo, useRef, useState } from "react";
import { Check, Columns2, PanelRightClose, PanelRightOpen, Plus, RefreshCw, SquareTerminal, TerminalSquare, X } from "lucide-react";
import { Terminal } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import "@xterm/xterm/css/xterm.css";
import type { StudioWorktree } from "../studio-projection";
import { worktreeIdentity, type WorkHandoff } from "../work-handoff";
import {sourceWorkSummary,terminalCreationKey,type SourceHistory} from "../work-handoff-plan";
import { StudioConfirmDialog, StudioInputDialog } from "./studio-dialog";

type Preset = "powershell" | "codex" | "claude";
type LocalAgentDiscovery = {
  observed_at: string;
  agents: {
    name: "codex" | "claude" | "orca";
    label: string;
    kind: "coding_agent" | "orchestrator";
    detected: boolean;
    terminal_preset_supported: boolean;
  }[];
};
type Session = {
  terminal_id: string;
  worktree: string;
  title: string;
  preset: Preset;
  created_at: string;
  running: boolean;
  process_id: number | null;
};
type Output = { terminal_id: string; cursor: number; output: string; truncated: boolean; running: boolean };
const samePath = (a: string, b: string) =>
  a.replace(/[\\/]+/g, "/").replace(/\/$/, "").toLowerCase()
  === b.replace(/[\\/]+/g, "/").replace(/\/$/, "").toLowerCase();
function failure(error: unknown) {
  return error instanceof Error ? error.message : "终端连接失败";
}
async function json<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const body: { detail?: string } = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : "HTTP " + response.status);
  }
  return response.status === 204 ? undefined as T : response.json() as Promise<T>;
}

function TerminalPane({
  session, token, report,
}: {
  session: Session; token: string; report: (id: string, running: boolean) => void;
}) {
  const element = useRef<HTMLDivElement | null>(null);
  const status = useRef(report);
  status.current = report;

  useEffect(() => {
    if (!element.current) return;
    const target = element.current;
    const terminal = new Terminal({
      cursorBlink: true, scrollback: 8000, fontSize: 12, lineHeight: 1.4,
      fontFamily: "'Cascadia Code', Consolas, monospace",
      theme: {
        background: "#171818", foreground: "#e8e8e3", cursor: "#d97757",
        selectionBackground: "#56483f", black: "#282828", red: "#ed9187",
        green: "#8ecb9c", yellow: "#e7bb7a", blue: "#84b1df",
        magenta: "#b99bd9", cyan: "#83c3c8", white: "#ededeb",
      },
    });
    const addon = new FitAddon();
    terminal.loadAddon(addon);
    terminal.open(target);
    terminal.focus();
    let cursor = 0;
    let running = session.running;
    let cancelled = false;
    let pending = false;
    let queue: Promise<void> = Promise.resolve();
    const root = "/studio/terminals/" + encodeURIComponent(session.terminal_id);
    const headers = { "Content-Type": "application/json", "X-RoAgent-Terminal-Key": token };
    const resize = () => {
      if (cancelled || !target.isConnected) return;
      try {
        addon.fit();
        void fetch(root + "/resize", {
          method: "POST", headers, body: JSON.stringify({ cols: terminal.cols, rows: terminal.rows }),
        }).catch(() => undefined);
      } catch { /* zero-height panes do not need resizing */ }
    };
    const observer = new ResizeObserver(resize);
    observer.observe(target);
    const input = terminal.onData((value) => {
      queue = queue.then(async () => {
        const response = await fetch(root + "/input", {
          method: "POST", headers, body: JSON.stringify({ data: value }),
        });
        if (!response.ok) throw new Error("write rejected");
      }).catch(() => {
        if (!cancelled) terminal.write("\r\n\x1b[31m[终端输入失败]\x1b[0m\r\n");
      });
    });
    const poll = async () => {
      if (cancelled || pending) return;
      pending = true;
      try {
        const response = await fetch(root + "/output?cursor=" + cursor, {
          headers: { "X-RoAgent-Terminal-Key": token },
        });
        const data = await json<Output>(response);
        if (cancelled) return;
        if (data.truncated) terminal.reset();
        cursor = data.cursor;
        if (data.output) terminal.write(data.output);
        if (running !== data.running) {
          running = data.running;
          status.current(session.terminal_id, running);
          if (!running) terminal.write("\r\n\x1b[90m[终端进程已退出]\x1b[0m\r\n");
        }
      } catch {
        // Temporary transport failure is unknown, not terminal exit.
      } finally {
        pending = false;
      }
    };
    resize();
    void poll();
    const tick = window.setInterval(() => void poll(), 240);
    return () => {
      cancelled = true;
      window.clearInterval(tick);
      observer.disconnect();
      input.dispose();
      terminal.dispose();
    };
  }, [session.terminal_id, token]);

  return (
    <section className="orca-terminal-pane" aria-label={session.title + " 本机终端"}>
      <div className="orca-terminal-pane-title">
        <TerminalSquare size={13} aria-hidden="true" />
        <span>{session.title}</span>
        <small>{session.running ? "运行中" : "已退出"}</small>
      </div>
      <div ref={element} className="orca-terminal-canvas" />
    </section>
  );
}

export function TerminalWorkspace({ selectedTree, preferredHandoffId }: {
  selectedTree: StudioWorktree | null;
  preferredHandoffId?: string | null;
}) {
  const [token, setToken] = useState("");
  const [handoffProtocolReady,setHandoffProtocolReady]=useState(false);
  const [agentDiscovery, setAgentDiscovery] = useState<LocalAgentDiscovery | null>(null);
  const [sessions, setSessions] = useState<Session[]>([]);
  const [handoffs, setHandoffs] = useState<WorkHandoff[]>([]);
  const [handoffDetailsOpen, setHandoffDetailsOpen] = useState(false);
  const handoffToggle = useRef<HTMLButtonElement>(null);
  const [handoffBusy, setHandoffBusy] = useState(false);
  const [startHandoffId,setStartHandoffId]=useState<string|null>(null);
  const [sourceHistory,setSourceHistory]=useState<SourceHistory|null>(null);
  const [sourceError,setSourceError]=useState("");
  const startGuard=useRef(false);
  const [reviewHandoffId, setReviewHandoffId] = useState<string | null>(null);
  const [reviewDraft, setReviewDraft] = useState("");
  const [renameTerminalId, setRenameTerminalId] = useState<string | null>(null);
  const [closeTerminalId, setCloseTerminalId] = useState<string | null>(null);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [splitId, setSplitId] = useState<string | null>(null);
  const [preset, setPreset] = useState<Preset>("powershell");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const mounted = useRef(true);
  const headers = useMemo(() => ({
    "Content-Type": "application/json", "X-RoAgent-Terminal-Key": token,
  }), [token]);
  const scoped = sessions.filter((item) => selectedTree && samePath(item.worktree, selectedTree.path));
  const selected = scoped.find((item) => item.terminal_id === activeId) ?? scoped[0] ?? null;
  const handoff = handoffs.find((item) => item.id === preferredHandoffId) ??
    handoffs.find((item) => item.status === "attached") ??
    handoffs.find((item) => item.status === "prepared") ??
    handoffs[0] ?? null;
  const split = scoped.find(
    (item) => item.terminal_id === splitId && item.terminal_id !== selected?.terminal_id,
  ) ?? null;
  const sourceSummary=handoff?.source_turn_id&&sourceHistory&&
    sourceHistory.conversation.id===handoff.source_conversation_id
    ?sourceWorkSummary(sourceHistory,handoff.source_turn_id):null;
  const sourceUnavailable=Boolean(handoff?.source_turn_id&&
    (!sourceHistory||sourceHistory.conversation.id!==handoff.source_conversation_id||
      worktreeIdentity(sourceHistory.conversation.worktree)!==worktreeIdentity(handoff.worktree)||
      sourceSummary?.status==="not_found"));
  const sourceTurn=handoff?.source_turn_id&&
    sourceHistory?.conversation.id===handoff.source_conversation_id
    ?sourceHistory.turns.find(turn=>turn.id===handoff.source_turn_id):null;
  const pendingHandoff=Boolean(handoff?.status==="prepared"&&selectedTree&&
    worktreeIdentity(handoff.worktree)===worktreeIdentity(selectedTree.path));
  // A handoff is a compact workbench status, not a permanent 240px transcript.
  // Changing Work ownership also discards an unsubmitted review editor draft.
  useEffect(()=>{
    setHandoffDetailsOpen(false);
    setReviewHandoffId(null);
    setReviewDraft("");
  },[selectedTree?.path,handoff?.id]);

  async function refreshHandoffs(accessToken = token, worktree = selectedTree?.path) {
    if (!accessToken || !worktree) return;
    const params = new URLSearchParams({worktree});
    const result = await json<WorkHandoff[]>(await fetch(
      "/studio/work/handoffs?" + params,
      {headers: {"X-RoAgent-Terminal-Key": accessToken}},
    ));
    if (mounted.current) setHandoffs(result);
  }

  async function refresh(accessToken = token) {
    if (!accessToken) return;
    const result = await json<Session[]>(await fetch("/studio/terminals", {
      headers: { "X-RoAgent-Terminal-Key": accessToken },
    }));
    if (mounted.current) setSessions(result);
  }
  useEffect(() => {
    mounted.current = true;
    let cancelled = false;
    void (async () => {
      try {
        const access = await json<{ token: string }>(await fetch("/studio/terminal-access"));
        if (cancelled) return;
        setToken(access.token);
        const version=await json<{work_handoff_protocol_version?:number}>(await fetch(
          "/studio/chat/config",{headers:{"X-RoAgent-Terminal-Key":access.token}},
        ));
        if(!cancelled)setHandoffProtocolReady(version.work_handoff_protocol_version===1);
        await refresh(access.token);
        try {
          const response = await fetch("/studio/agents", {
            headers: { "X-RoAgent-Terminal-Key": access.token },
          });
          const discovered = await json<LocalAgentDiscovery>(response);
          if (!cancelled) setAgentDiscovery(discovered);
        } catch {
          // A missing discovery endpoint must not disable the native PowerShell fallback.
          if (!cancelled) setAgentDiscovery(null);
        }
      } catch (e) {
        if (!cancelled) setError(failure(e));
      }
    })();
    return () => { cancelled = true; mounted.current = false; };
  }, []);

  useEffect(() => {
    if (!token || !selectedTree?.path) {
      setHandoffs([]);
      return;
    }
    let stale = false;
    const tree = selectedTree.path;
    const params = new URLSearchParams({worktree:tree});
    void fetch("/studio/work/handoffs?" + params,
      {headers: {"X-RoAgent-Terminal-Key": token}},
    ).then((response) => json<WorkHandoff[]>(response)).then((data) => {
      if (stale || !mounted.current) return;
      setHandoffs(data);
      const preferred = data.find((item) => item.id === preferredHandoffId);
      if (preferred?.terminal_id &&
          sessions.some((item) => item.terminal_id === preferred.terminal_id)) {
        setActiveId(preferred.terminal_id);
      }
    }).catch((err) => {
      if (!stale) setError(failure(err));
    });
    return () => { stale = true; };
  }, [token, selectedTree?.path, preferredHandoffId]);

  useEffect(()=>{
    setSourceHistory(null);setSourceError("");
    if(!token||!handoff?.source_conversation_id||!handoff.source_turn_id)return;
    const abort=new AbortController();
    const sourceConversation=handoff.source_conversation_id;
    const sourceTurn=handoff.source_turn_id;
    void fetch("/studio/chat/conversations/"+encodeURIComponent(sourceConversation),{
      headers:{"X-RoAgent-Terminal-Key":token},signal:abort.signal,cache:"no-store",
    }).then(json<SourceHistory>).then(result=>{
      if(abort.signal.aborted)return;
      if(worktreeIdentity(result.conversation.worktree)!==worktreeIdentity(handoff.worktree)||
        !result.turns.some(turn=>turn.id===sourceTurn)){
        throw Error("来源 Chat 回合无法匹配当前 Work 工作区");
      }
      setSourceHistory(result);
    }).catch((error:unknown)=>{
      if(!abort.signal.aborted)setSourceError(failure(error));
    });
    return ()=>abort.abort();
  },[token,handoff?.id,handoff?.source_conversation_id,handoff?.source_turn_id]);

  const detected = (name: "codex" | "claude") =>
    agentDiscovery?.agents.some((item) =>
      item.name === name && item.detected && item.terminal_preset_supported) ?? false;

  const recognizedAgents = agentDiscovery?.agents.filter(
    (item) => item.detected && item.terminal_preset_supported,
  ).length ?? 0;
  const closeHandoffDetails = () => {
    setHandoffDetailsOpen(false);
    handoffToggle.current?.focus();
  };

  const report = (id: string, running: boolean) => {
    setSessions((all) => all.map((item) => item.terminal_id === id ? { ...item, running } : item));
  };

  async function create(kind = preset, asSplit = false, attachTo: string | null = null) {
    if (!selectedTree || !token || busy || startGuard.current) return;
    const proposal=attachTo?handoffs.find(item=>item.id===attachTo):null;
    if(attachTo&&(!handoffProtocolReady||!proposal||proposal.status!=="prepared"||
      (proposal.source_turn_id&&sourceUnavailable))){
      setError("无法验证来源回合或交接单状态，未创建终端。");return;
    }
    startGuard.current=true;
    setBusy(true);
    setError("");
    try {
      const item = await json<Session>(await fetch("/studio/terminals", {
        method: "POST", headers,
        body: JSON.stringify({
          worktree: selectedTree.path,preset:kind,
          ...(proposal?{request_id:terminalCreationKey(proposal)}:{}),
        }),
      }));
      setSessions((all) => all.some(old=>old.terminal_id===item.terminal_id)
        ?all.map(old=>old.terminal_id===item.terminal_id?item:old)
        :[...all,item]);
      if (attachTo) {
        const updated = await json<WorkHandoff>(await fetch(
          "/studio/work/handoffs/" + encodeURIComponent(attachTo) + "/attach",
          {method: "POST", headers, body: JSON.stringify({terminal_id: item.terminal_id})},
        ));
        setHandoffs((list) => list.map((current) =>
          current.id === updated.id ? updated : current));
      }
      if (asSplit && selected) {
        setSplitId(item.terminal_id);
      } else {
        setActiveId(item.terminal_id);
        setSplitId(null);
      }
    } catch (e) {
      setError(failure(e)+
        (proposal?"。如果终端创建结果未确认，已刷新现有清单；再次确认将使用同一请求身份，不自动执行命令。":""));
      if(proposal)await Promise.allSettled([refresh(),refreshHandoffs()]);
    } finally {startGuard.current=false;setBusy(false); }
  }

  async function reviewHandoff(record: WorkHandoff) {
    if (!record.terminal_id || handoffBusy || !token ||
        reviewHandoffId !== record.id || reviewDraft.trim().length < 15) return;
    const note = reviewDraft.trim();
    setHandoffBusy(true);
    setError("");
    try {
      const updated = await json<WorkHandoff>(await fetch(
        "/studio/work/handoffs/" + encodeURIComponent(record.id) + "/review",
        {method:"POST", headers, body:JSON.stringify({
          terminal_id:record.terminal_id, note,
        })},
      ));
      setHandoffs((list) => list.map((item) => item.id === updated.id ? updated : item));
      setReviewHandoffId(null);
      setReviewDraft("");
    } catch (err) {
      setError(failure(err));
    } finally {
      setHandoffBusy(false);
    }
  }

  async function close(item: Session) {
    try {
      await json<void>(await fetch(
        "/studio/terminals/" + encodeURIComponent(item.terminal_id),
        { method: "DELETE", headers },
      ));
      setSessions((all) => all.filter((entry) => entry.terminal_id !== item.terminal_id));
      if (activeId === item.terminal_id) setActiveId(null);
      if (splitId === item.terminal_id) setSplitId(null);
    } catch (e) { setError(failure(e)); }
  }

  async function rename(item: Session, title: string) {
    if (!title.trim()) return;
    try {
      const updated = await json<Session>(await fetch(
        "/studio/terminals/" + encodeURIComponent(item.terminal_id),
        { method: "PATCH", headers, body: JSON.stringify({ title: title.trim() }) },
      ));
      setSessions((all) => all.map((entry) => entry.terminal_id === item.terminal_id ? updated : entry));
    } catch (e) { setError(failure(e)); }
  }

  return (
    <section className="orca-terminal-workspace" aria-label="Orca 风格终端管理">
      {renameTerminalId && sessions.find((item) => item.terminal_id === renameTerminalId) ? (
        <StudioInputDialog title="终端重命名" label="终端标签名称"
          initialValue={sessions.find((item) => item.terminal_id === renameTerminalId)?.title ?? ""}
          maxLength={75} confirmLabel="保存名称"
          onCancel={() => setRenameTerminalId(null)}
          onSubmit={(title) => {
            const target = sessions.find((item) => item.terminal_id === renameTerminalId);
            setRenameTerminalId(null);
            if (target) void rename(target, title);
          }} />
      ) : null}
      {closeTerminalId && sessions.find((item) => item.terminal_id === closeTerminalId) ? (
        <StudioConfirmDialog title="关闭运行中的终端"
          description="关闭将终止此终端拥有的 PowerShell 或智能体进程；不会删除已有 Git 工作树。"
          confirmLabel="关闭终端" destructive
          onCancel={() => setCloseTerminalId(null)}
          onConfirm={() => {
            const target = sessions.find((item) => item.terminal_id === closeTerminalId);
            setCloseTerminalId(null);
            if (target) void close(target);
          }} />
      ) : null}
      {startHandoffId&&handoff?.id===startHandoffId?
        <StudioConfirmDialog title="确认启动 Work 终端"
          description={
            "交接来源："+(handoff.source_conversation_id||"未绑定")+"，回合："+(handoff.source_turn_id||"旧版未记录")+
            "。目标工作区："+handoff.worktree+
            "。只有点击确认才会创建并关联一个 PowerShell 终端。"+
            "不会自动执行 Chat 输出、写入文件或改变 Runtime Task 状态。"+
            (sourceSummary?.partial?" 来源包含部分／失败结果，请先核实。":"")
          }
          confirmLabel="确认启动空白 PowerShell"
          onCancel={()=>setStartHandoffId(null)}
          onConfirm={()=>{
            setStartHandoffId(null);
            void create("powershell",false,handoff.id);
          }}
        />:null}
      {handoff && selectedTree && worktreeIdentity(handoff.worktree) === worktreeIdentity(selectedTree.path) ? (
        <div className="studio-work-handoff" aria-label="Chat 到 Work 工作交接">
          <div className="studio-work-handoff-bar">
            <div className="studio-work-handoff-summary">
              <strong>Chat → Work</strong>
              <span className="studio-work-handoff-state">{handoff.status === "prepared"
                ? handoff.terminal_lost_at ? "待恢复" : "待启动"
                : handoff.status === "attached" ? "已关联"
                : handoff.status === "reviewed" ? "已验收" : "已归档"}</span>
              <span className="studio-work-handoff-preview"
                title={sourceTurn?.text||"查看交接详情以核对来源"}>
                {sourceTurn?.text||"打开详情核对任务来源"}
              </span>
              {sourceUnavailable?<span className="studio-work-handoff-warning">来源待核验</span>:
                sourceSummary?.partial?<span className="studio-work-handoff-warning">含待核实结果</span>:null}
            </div>
          </div>
          {handoffDetailsOpen ? <aside className="studio-work-handoff-panel"
            role="region" id="studio-work-handoff-panel" aria-label="Chat 到 Work 交接详情"
            onKeyDown={event=>{if(event.key==="Escape"){event.stopPropagation();closeHandoffDetails();}}}>
            <div className="studio-work-handoff-panel-heading">
              <strong>来源与执行证据</strong>
              <button type="button" aria-label="关闭交接详情" onClick={closeHandoffDetails}>
                <X size={15} aria-hidden="true"/>
              </button>
            </div>
            <div className="studio-work-handoff-content">
            <strong>Chat → Work <span>{handoff.status === "prepared"
              ? handoff.terminal_lost_at ? "前次终端已断开，待重新关联" : "待开始"
              : handoff.status === "attached" ? "终端已关联，等待人工核验"
                : handoff.status === "reviewed" ? "已记录人工验收" : "已归档"}</span></strong>
            {sourceTurn?.text?<p className="studio-work-handoff-goal" title={sourceTurn.text}>
              {sourceTurn.text.slice(0,180)}{sourceTurn.text.length>180?"…":""}
            </p>:null}
            <small>来源 Chat：{handoff.source_conversation_id
              ?handoff.source_conversation_id.slice(0,12)+"…":"旧版未绑定"} ·
              工作区：{handoff.worktree}</small>
            <details className="studio-work-source-identity">
              <summary>查看完整来源对话与回合 ID</summary>
              <small>来源对话：{handoff.source_conversation_id??"旧版未绑定对话"}</small>
              <small>来源回合：{handoff.source_turn_id??"旧版未绑定回合"}</small>
            </details>
            {handoff.source_turn_id&&sourceSummary?
              <div className="studio-work-source-evidence" aria-label="交接来源与子智能体证据">
                <strong>Chat 回合：{sourceSummary.status==="completed"?"已确认回复结束":
                  sourceSummary.status==="failed"?"执行失败":
                  sourceSummary.status==="unknown"?"结果未确认":"状态需核实"}</strong>
                <small>真实 Sub：{sourceSummary.successfulChildren} 个完成，
                  {sourceSummary.failedChildren} 个失败或部分结果，
                  共 {sourceSummary.children.length} 个；工具 {sourceSummary.toolCount} 次，
                  证据 {sourceSummary.evidenceIds.length} 项。</small>
                {sourceSummary.children.map(child=><small key={child.id}>
                  {child.name}：{child.state}{child.summary?" · "+child.summary.slice(0,120):""}
                </small>)}
                {sourceSummary.partial?<small className="studio-work-source-warning">
                  此来源有未确认或部分失败内容，只能作为需要复核的依据。
                </small>:null}
              </div>
              :handoff.source_turn_id?<small className="studio-work-source-warning">
                  {sourceError||"正在核实 Chat 回合与持久化执行记录…"}
                  在来源回合得到验证前，禁止启动交接终端。
                </small>:<small>旧版交接只保留摘要，没有明确绑定 Chat 回合。</small>}
            <details className="studio-work-task-text"><summary>查看待执行的交接说明</summary>
              <pre>{handoff.task_text}</pre></details>
            <small>此交接只创建工作提案；不会自动把模型文字执行为命令，
              也不会将 Runtime Task 标记完成。</small>
            {handoff.terminal_lost_at && handoff.status === "prepared" ? (
              <small className="studio-work-recovery">
                上次终端 {handoff.previous_terminal_id || "未知"} 已不属于当前 Runtime；
                原任务不会自动重发。可显式创建新终端继续。
              </small>
            ) : null}
            {handoff.review_note ? <small className="studio-work-review">验收记录：{handoff.review_note}</small> : null}
            {handoff.status === "attached" && reviewHandoffId === handoff.id ? (
              <div className="studio-work-review-editor" aria-label="Work 验收编辑器">
                <label htmlFor="studio-work-review-note">
                  人工验收说明（仅记录本机观察结果，不会更改 Runtime Task 状态）
                </label>
                <textarea id="studio-work-review-note" aria-label="Work 验收说明"
                  rows={3} minLength={15} maxLength={1000}
                  placeholder="写明已执行的检查、结果和未验证的边界……"
                  value={reviewDraft} onChange={(event) => setReviewDraft(event.target.value)} />
                <div className="studio-work-review-buttons">
                  <button type="button" aria-label="提交 Work 验收"
                    disabled={handoffBusy || reviewDraft.trim().length < 15}
                    onClick={() => void reviewHandoff(handoff)}>
                    {handoffBusy ? "正在保存…" : "确认记录"}
                  </button>
                  <button type="button" aria-label="取消 Work 验收编辑"
                    disabled={handoffBusy}
                    onClick={() => { setReviewHandoffId(null); setReviewDraft(""); }}>
                    取消
                  </button>
                </div>
              </div>
            ) : null}
            </div>
          </aside> : null}
          <div className="studio-work-handoff-actions">
            <button type="button" className="studio-work-handoff-toggle" ref={handoffToggle}
              aria-label={handoffDetailsOpen?"收起交接详情":"查看交接详情"}
              aria-expanded={handoffDetailsOpen}
              aria-controls={handoffDetailsOpen?"studio-work-handoff-panel":undefined}
              title={handoffDetailsOpen?"收起来源与 Sub 证据":"在侧边查看来源与 Sub 证据"}
              onClick={()=>setHandoffDetailsOpen(open=>!open)}>
              {handoffDetailsOpen?<PanelRightClose size={15} aria-hidden="true"/>:
                <PanelRightOpen size={15} aria-hidden="true"/>}
              <span>{handoffDetailsOpen?"收起":"详情"}</span>
            </button>
            {handoff.status === "prepared" ? (
              <button type="button" aria-label="创建交接终端"
                disabled={busy || handoffBusy || !token || sourceUnavailable||!handoffProtocolReady}
                title={!handoffProtocolReady?"后端尚未更新 Work 交接协议，请安全重启":undefined}
                onClick={()=>setStartHandoffId(handoff.id)}>
                确认启动 Work 终端
              </button>
            ) : handoff.status === "attached" ? (
              <button type="button" aria-label="记录 Work 验收"
                disabled={handoffBusy || !token}
                onClick={() => { setHandoffDetailsOpen(true); setReviewHandoffId(handoff.id); setReviewDraft(""); setError(""); }}>
                记录人工验收
              </button>
            ) : null}
            <button type="button" className="studio-work-handoff-refresh" aria-label="刷新交接状态"
              onClick={() => void refreshHandoffs().catch(err => setError(failure(err)))}>
              <RefreshCw size={15} aria-hidden="true" />
            </button>
          </div>
        </div>
      ) : null}
      <header className="orca-terminal-toolbar">
        <div className="orca-terminal-worktree-heading">
          <strong>{selectedTree?.label || "选择一个工作树"}</strong>
          <small title={selectedTree?.path}>{selectedTree?.path || "在工作树内直接管理终端"}</small>
        </div>
        <div className="orca-terminal-actions">
          <select aria-label="终端启动类型" value={preset}
            disabled={!selectedTree || !token}
            onChange={(event) => setPreset(event.target.value as Preset)}>
            <option value="powershell">PowerShell</option>
            <option value="codex" disabled={!detected("codex")}>Codex{detected("codex") ? "" : " · 未识别"}</option>
            <option value="claude" disabled={!detected("claude")}>Claude{detected("claude") ? "" : " · 未识别"}</option>
          </select>
          <button type="button" className="orca-terminal-primary"
            aria-label={handoff?"新建独立终端":"新建终端"}
            title={handoff?"独立终端不会关联当前 Chat → Work 交接单":undefined}
            disabled={!selectedTree || !token || busy} onClick={() => void create()}>
            <Plus size={15} aria-hidden="true" /> {handoff?"独立终端":"新终端"}
          </button>
        </div>
      </header>
      {error ? <div className="orca-terminal-error" role="alert">{error}</div> : null}

      <div className="orca-terminal-tabbar" role="tablist" aria-label="工作树终端标签">
        {scoped.map((item) => (
          <div key={item.terminal_id}
            className={selected?.terminal_id === item.terminal_id ? "orca-terminal-tab active" : "orca-terminal-tab"}>
            <button type="button" role="tab"
              aria-selected={selected?.terminal_id === item.terminal_id}
              title="切换终端；双击修改名称"
              onDoubleClick={() => setRenameTerminalId(item.terminal_id)}
              onClick={() => { setActiveId(item.terminal_id); setSplitId(null); }}>
              <span className={item.running ? "orca-terminal-live" : "orca-terminal-dead"} />
              {item.title}
            </button>
            <button type="button" className="orca-terminal-tab-close"
              aria-label={"关闭 " + item.title} onClick={() => {
                if (item.running) setCloseTerminalId(item.terminal_id);
                else void close(item);
              }}>
              <X size={12} aria-hidden="true" />
            </button>
          </div>
        ))}
        <button type="button" className="orca-terminal-add-tab"
          aria-label={handoff?"添加独立终端标签":"添加终端标签"}
          title={handoff?"新建独立终端，不关联当前交接单":"添加 PowerShell 终端"}
          disabled={!selectedTree || !token || busy}
          onClick={() => void create("powershell")}>
          <Plus size={14} aria-hidden="true" />
        </button>
        {selected ? (
          <button type="button" className="orca-terminal-split-btn" aria-label="左右分屏终端"
            disabled={busy || scoped.length >= 8} onClick={() => void create("powershell", true)}>
            <Columns2 size={15} aria-hidden="true" />
          </button>
        ) : null}
        {split ? (
          <button type="button" className="orca-terminal-unsplit-btn"
            onClick={() => setSplitId(null)}>退出分屏</button>
        ) : null}
        <button type="button" className="orca-terminal-refresh-btn"
          aria-label="刷新终端清单" disabled={!token}
          onClick={() => void refresh().catch((e) => setError(failure(e)))}>
          <RefreshCw size={14} aria-hidden="true" />
        </button>
      </div>

      <div className={split ? "orca-terminal-display split" : "orca-terminal-display"}>
        {selected && token ? (
          <>
            <TerminalPane key={selected.terminal_id} session={selected} token={token} report={report} />
            {split ? <TerminalPane key={split.terminal_id} session={split} token={token} report={report} /> : null}
          </>
        ) : (
          <div className="orca-terminal-placeholder">
            <SquareTerminal size={31} strokeWidth={1.4} aria-hidden="true" />
            <h3>{pendingHandoff?"Chat 交接等待终端确认":
              selectedTree?"在此工作树打开终端":"从左边选择工作树"}</h3>
            <p>{pendingHandoff?
              sourceUnavailable?"交接来源正在核实；核实前不能启动关联终端。":
              !handoffProtocolReady?"当前后端尚未启用 Work 交接，请安全重启后继续。":
              "请点击上方「确认启动 Work 终端」。这样创建的终端才会关联这次 Chat 的来源与 Sub 记录。":
              "不用创建 Task 或填写表单。终端可直接输入命令，或启动 Codex / Claude。"}</p>
            {selectedTree && token && !pendingHandoff ? (
              <button type="button" className="orca-terminal-primary" onClick={() => void create("powershell")}>
                <Plus size={15} aria-hidden="true" /> 打开 PowerShell
              </button>
            ) : null}
          </div>
        )}
      </div>

      <footer className="orca-terminal-footer">
        <span><Check size={12} aria-hidden="true" /> 本机真实 PTY · 不代表 Runtime Task 完成</span>
        <span>{scoped.length} 个终端 · 本机识别到 {recognizedAgents} 个 Agent</span>
      </footer>
    </section>
  );
}
