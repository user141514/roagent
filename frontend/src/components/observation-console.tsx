import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity, ArrowLeft, ArrowRight, Check, Clock3, GitBranch, GitCommitHorizontal,
  Network, RefreshCw, ShieldCheck,
} from "lucide-react";
import {
  observationGroups, projectObservation, type ChatObservationEvent,
  type ChatObservationTurn, type ObservationInput, type ObservedRecord,
  type ObservationSource, type RuntimeObservationEvent,
  type WorkObservationHandoff, type WorkObservationTerminal,
} from "../observation-projection";
import { WatercolorMark } from "./watercolor-mark";

type Pane = "timeline" | "facts" | "graph";
type SourceStatus = Record<ObservationSource, "ok" | "failed" | "pending">;
type ObservedResult = {
  input: ObservationInput;
  status: SourceStatus;
  notes: string[];
  checkedAt: string;
};

const SOURCES: Record<ObservationSource, { name: string; sub: string }> = {
  runtime: { name: "运行事件", sub: "Runtime Core" },
  chat: { name: "对话事件", sub: "Studio Chat" },
  work: { name: "工作记录", sub: "Studio Work" },
};
const EMPTY: ObservationInput = {
  runtimeEvents: [], chatEvents: [], chatTurns: [], handoffs: [], terminals: [],
};
const INITIAL_STATUS: SourceStatus = { runtime: "pending", chat: "pending", work: "pending" };

async function readJson<T>(url: string, signal: AbortSignal, token?: string): Promise<T> {
  const response = await fetch(url, {
    signal, cache: "no-store",
    headers: token ? { "X-RoAgent-Terminal-Key": token } : undefined,
  });
  if (!response.ok) throw new Error("HTTP " + response.status);
  return await response.json() as T;
}

/** Multiple read-only owners; independent failure never becomes an empty success. */
async function observe(signal: AbortSignal): Promise<ObservedResult> {
  const input: ObservationInput = {
    runtimeEvents: [], chatEvents: [], chatTurns: [], handoffs: [], terminals: [],
  };
  const status: SourceStatus = { runtime: "pending", chat: "pending", work: "pending" };
  const notes: string[] = [];
  const coreRequest = readJson<RuntimeObservationEvent[]>("/events", signal)
    .then((rows) => {
      input.runtimeEvents = rows.slice(-140); status.runtime = "ok";
      if (rows.length > 140) notes.push("运行事件仅显示最新 140 条。");
    })
    .catch((e: unknown) => {
      if (signal.aborted) return;
      status.runtime = "failed";
      notes.push("运行事件暂时无法读取：" + (e instanceof Error ? e.message : "未知错误"));
    });

  try {
    const { token } = await readJson<{ token: string }>("/studio/terminal-access", signal);
    const [conversations, terminals, handoffs] = await Promise.allSettled([
      readJson<Array<{id: string; worktree: string; updated_at: string}>>(
        "/studio/chat/conversations", signal, token),
      readJson<WorkObservationTerminal[]>("/studio/terminals", signal, token),
      readJson<WorkObservationHandoff[]>("/studio/observations/handoffs", signal, token),
    ]);
    if (conversations.status === "fulfilled") {
      status.chat = "ok";
      const recent = conversations.value.slice(0, 6);
      const histories = await Promise.allSettled(recent.map(async (conversation) => {
        const [history, events] = await Promise.allSettled([
          readJson<{ turns: ChatObservationTurn[] }>(
            "/studio/chat/conversations/" + encodeURIComponent(conversation.id), signal, token),
          readJson<ChatObservationEvent[]>(
            "/studio/chat/conversations/" + encodeURIComponent(conversation.id) + "/events?after=0",
            signal, token),
        ]);
        return { history, events };
      }));
      histories.forEach((result) => {
        if (result.status !== "fulfilled") {
          status.chat = "failed"; return;
        }
        if (result.value.history.status === "fulfilled") {
          input.chatTurns.push(...result.value.history.value.turns.slice(-12));
        } else status.chat = "failed";
        if (result.value.events.status === "fulfilled") {
          input.chatEvents.push(...result.value.events.value.filter((e) => e.kind !== "delta"));
          if (result.value.events.value.length >= 300) {
            notes.push("部分较长对话只读取了首批事件；回合当前状态仍由持久记录给出。");
          }
        } else status.chat = "failed";
      });
      if (conversations.value.length > 6)
        notes.push("对话记录仅检查最近 6 个会话。");
    } else status.chat = "failed";

    if (terminals.status === "fulfilled") input.terminals = terminals.value;
    if (handoffs.status === "fulfilled") input.handoffs = handoffs.value;
    status.work = terminals.status === "fulfilled" && handoffs.status === "fulfilled"
      ? "ok" : "failed";
    if (status.chat === "failed") notes.push("部分 Chat 记录暂时无法读取。");
    if (status.work === "failed") notes.push("部分 Work 记录暂时无法读取。");
  } catch {
    if (!signal.aborted) {
      status.chat = "failed"; status.work = "failed";
      notes.push("Studio 记录不可读取，请确认本机应用已连接。");
    }
  }

  await coreRequest;
  if (signal.aborted) throw new Error("aborted");
  return { input, status, notes: [...new Set(notes)], checkedAt: new Date().toISOString() };
}

function dateLabel(value: string) {
  const parsed = Date.parse(value);
  return Number.isFinite(parsed)
    ? new Intl.DateTimeFormat("zh-CN", { month: "2-digit", day: "2-digit", hour: "2-digit",
        minute: "2-digit", second: "2-digit", hour12: false }).format(parsed)
    : "时间未知";
}
function proofLabel(item: ObservedRecord) {
  return item.proof === "event" ? "已记录事件" : "当前状态";
}
function shorten(text: string, size = 38) {
  return text.length > size ? text.slice(0, size) + "…" : text;
}
const panes: Array<{ id: Pane; label: string; description: string; icon: typeof Clock3 }> = [
  { id: "timeline", label: "时间线", description: "按时间看发生了什么", icon: Clock3 },
  { id: "facts", label: "事实", description: "查看每条记录的依据", icon: ShieldCheck },
  { id: "graph", label: "图谱", description: "按事件与对象看关系", icon: Network },
];

export function ObservationConsole({ onExit }: { onExit: () => void }) {
  const [pane, setPane] = useState<Pane>("timeline");
  const [result, setResult] = useState<ObservedResult>({
    input: EMPTY, status: INITIAL_STATUS, notes: [], checkedAt: "",
  });
  const [loading, setLoading] = useState(true);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const latest = useRef<AbortController | null>(null);

  const refresh = useCallback(async () => {
    latest.current?.abort();
    const controller = new AbortController();
    latest.current = controller;
    setLoading(true);
    try {
      const next = await observe(controller.signal);
      if (!controller.signal.aborted) setResult(next);
    } catch {
      /* A later observer owns the next UI state. */
    } finally {
      if (latest.current === controller && !controller.signal.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
    // Electron test windows and background panes can be document.hidden even
    // while their observation UI remains mounted. Poll only while mounted,
    // never make visibility a prerequisite for seeing a new durable event.
    const timer = window.setInterval(() => { void refresh(); }, 7000);
    return () => {
      window.clearInterval(timer);
      latest.current?.abort();
    };
  }, [refresh]);

  const records = useMemo(() => projectObservation(result.input), [result.input]);
  const groups = useMemo(() => observationGroups(records), [records]);
  const selected = records.find((item) => item.id === selectedId) ?? records[0] ?? null;
  const eventCount = records.filter((item) => item.proof === "event").length;
  const sourceFailures = Object.values(result.status).filter((value) => value === "failed").length;
  const showDetail = (id: string) => { setSelectedId(id); setPane("facts"); };
  const allSourcesFailed = sourceFailures === 3;
  const empty = !records.length;

  return (
    <div className="observation-console">
      <header className="observation-header">
        <div className="observation-brand">
          <WatercolorMark size={35} />
          <div><strong>观察台</strong><span>只展示已观察到的记录</span></div>
        </div>
        <div className="observation-toolbar">
          <span className="observation-updated" role="status">
            {loading && !result.checkedAt ? "正在读取…" :
              result.checkedAt ? "上次检查 " + dateLabel(result.checkedAt) : "尚未检查"}
          </span>
          <button type="button" className="observation-icon-button" aria-label="刷新观察"
            disabled={loading} onClick={() => void refresh()}>
            <RefreshCw size={17} aria-hidden="true" className={loading ? "refresh-spinning" : ""} />
            <span>刷新</span>
          </button>
          <button type="button" className="observation-exit" aria-label="返回 Studio"
            onClick={onExit}>
            <ArrowLeft size={16} aria-hidden="true" /><span>返回 Studio</span>
          </button>
        </div>
      </header>

      <main className="observation-main">
        <div className="observation-intro">
          <div>
            <span className="observation-eyebrow">已观察的记录</span>
            <h1>让执行留下看得懂的证据。</h1>
            <p>在 Studio 执行操作，回到这里查看变化。这里只负责观察，不会替你运行任务。</p>
          </div>
          <span className="observation-count">{records.length} 条记录<span>其中 {eventCount} 条事件</span></span>
        </div>

        <nav className="observation-tabs" aria-label="观察台板块">
          {panes.map((tab) => {
            const Icon = tab.icon;
            return <button type="button" key={tab.id} className={pane === tab.id ? "selected" : ""}
              aria-current={pane === tab.id ? "page" : undefined} onClick={() => setPane(tab.id)}>
              <Icon size={17} aria-hidden="true" />
              <span>{tab.label}<small>{tab.description}</small></span>
            </button>;
          })}
        </nav>

        {result.notes.length ? (
          <div className="observation-warnings" role="status">
            {result.notes.map((note) => <span key={note}>{note}</span>)}
          </div>
        ) : null}
        {allSourcesFailed ? <div className="observation-error" role="alert">
          目前无法读取事件来源，不能据此判断任务是否执行。请检查本机服务并刷新。
        </div> : null}

        {empty ? (
          <div className="observation-empty">
            {loading && !result.checkedAt ? <Activity size={23} aria-hidden="true" /> :
              <GitCommitHorizontal size={23} aria-hidden="true" />}
            <h2>{loading && !result.checkedAt ? "正在读取历史记录" :
              allSourcesFailed ? "尚未取得记录" : "目前还没有观察到相关记录"}</h2>
            <p>你可以返回 Studio，发送一条真实 Chat 消息，或在 Work 完成一次交接；
              再回来看时间线、事实和图谱如何变化。</p>
            <button type="button" onClick={onExit}>返回 Studio 自己试一次 <ArrowRight size={15} aria-hidden="true" /></button>
            <small>无记录不等于没有执行；没有证据就不显示成功。</small>
          </div>
        ) : pane === "timeline" ? (
          <section className="observation-timeline" aria-label="时间线">
            <div className="observation-section-heading">
              <h2>时间线</h2><span>最近观察到的记录 · 新的在前</span>
            </div>
            <div className="observation-timeline-items">
              {records.slice(0, 100).map((item) => (
                <button key={item.id} type="button" className="observation-timeline-row"
                  onClick={() => showDetail(item.id)}>
                  <time dateTime={item.at}>{dateLabel(item.at)}</time>
                  <span className={"observation-dot " + item.source} aria-hidden="true" />
                  <span className="observation-timeline-content">
                    <span className="observation-meta">
                      {SOURCES[item.source].name} · {proofLabel(item)}
                    </span>
                    <strong>{item.title}</strong>
                    <small>{shorten(item.objectId, 52)}</small>
                  </span>
                  <ArrowRight size={16} aria-hidden="true" />
                </button>
              ))}
            </div>
            {records.length > 100 ? <p className="observation-truncation">这里只展示最近 100 条记录。</p> : null}
          </section>
        ) : pane === "facts" ? (
          <section className="observation-facts" aria-label="事实">
            <div className="observation-section-heading">
              <h2>事实</h2><span>每个结论都能找到一条原始记录</span>
            </div>
            <div className="observation-facts-layout">
              <div className="observation-facts-index">
                {records.slice(0, 80).map((item) => (
                  <button type="button" key={item.id} onClick={() => setSelectedId(item.id)}
                    aria-pressed={selected?.id === item.id} className={selected?.id === item.id ? "selected" : ""}>
                    <span>{SOURCES[item.source].name} · {dateLabel(item.at)}</span>
                    <strong>{item.title}</strong>
                  </button>
                ))}
              </div>
              {selected ? (
                <article className="observation-fact-detail">
                  <span className="observation-fact-proof">
                    {selected.proof === "event" ? <Check size={14} aria-hidden="true" /> :
                      <Clock3 size={14} aria-hidden="true" />}
                    {proofLabel(selected)}
                  </span>
                  <h3>{selected.title}</h3>
                  <p>{selected.detail}</p>
                  <dl>
                    <div><dt>记录来源</dt><dd>{SOURCES[selected.source].name}</dd></div>
                    <div><dt>记录时间</dt><dd>{dateLabel(selected.at)}</dd></div>
                    {selected.status ? <div><dt>当前状态</dt><dd>{selected.status}</dd></div> : null}
                  </dl>
                  <details className="observation-raw-evidence">
                    <summary>查看原始依据</summary>
                    <dl>
                      <div><dt>来源系统</dt><dd>{SOURCES[selected.source].sub}</dd></div>
                      <div><dt>对象</dt><dd>{selected.objectType} · {selected.objectId}</dd></div>
                      <div><dt>记录 ID</dt><dd>{selected.reference}</dd></div>
                      {selected.linkedConversationId ? (
                        <div><dt>关联对话</dt><dd>{selected.linkedConversationId}</dd></div>
                      ) : null}
                      {selected.outputDigest ? (
                        <div><dt>输出证据指纹</dt><dd>{selected.outputDigest}</dd></div>
                      ) : null}
                      <div><dt>事件类型</dt><dd>{selected.kind}</dd></div>
                    </dl>
                  </details>
                  <p className="observation-fact-limit">只确认记录本身。没有独立验收结果时，不推断任务成功。</p>
                </article>
              ) : null}
            </div>
          </section>
        ) : (
          <section className="observation-graph" aria-label="按事件分组的图谱">
            <div className="observation-section-heading">
              <h2>事件图谱</h2><span>按来源与对象分组 · 同一对象的记录按时间排列</span>
            </div>
            <p className="observation-graph-note">
              每个节点是一条真实事件或已有状态快照。连接线只表示同一对象的记录顺序，不代表因果。
            </p>
            <div className="observation-graph-groups">
              {groups.map((group) => (
                <section className="observation-graph-group" key={group.source}>
                  <header>
                    <GitBranch size={17} aria-hidden="true" />
                    <div><strong>{SOURCES[group.source].name}</strong><span>{SOURCES[group.source].sub}</span></div>
                    <small>{group.count}</small>
                  </header>
                  <div className="observation-graph-chains">
                    {group.chains.slice(0, 8).map((chain) => (
                      <div className="observation-graph-chain" key={chain.objectId}>
                        <div className="observation-chain-object" title={chain.objectId}>
                          {shorten(chain.objectId, 34)}
                        </div>
                        <div className="observation-chain-nodes">
                          {chain.nodes.slice(-10).map((node) => (
                            <button type="button" key={node.id} onClick={() => showDetail(node.id)}
                              className={node.proof === "event" ? "event" : "snapshot"}
                              title={proofLabel(node) + " · " + node.reference}>
                              <span>{shorten(node.title, 21)}</span>
                              <small>{dateLabel(node.at)}</small>
                              {node.linkedConversationId ? (
                                <small className="observation-graph-link">
                                  ↳ 来源对话 {shorten(node.linkedConversationId, 16)}
                                </small>
                              ) : null}
                            </button>
                          ))}
                        </div>
                      </div>
                    ))}
                  </div>
                  {group.chains.length > 8 ? <small className="observation-graph-more">
                    每个来源仅展示最近的 8 个对象。</small> : null}
                </section>
              ))}
            </div>
          </section>
        )}

        <footer className="observation-footer">
          <span><ShieldCheck size={15} aria-hidden="true" /> 仅查看记录，不执行命令</span>
          <span>时间相近不代表互相导致</span>
        </footer>
      </main>
    </div>
  );
}
