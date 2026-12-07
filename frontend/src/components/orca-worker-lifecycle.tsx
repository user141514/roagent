import { useCallback, useEffect, useState } from "react";
import { Activity, RefreshCw, ShieldCheck, TimerReset } from "lucide-react";

export type OrcaWorkerLifecycleReport = {
  enabled: boolean;
  standalone_monitor: {
    state: "missing" | "recent" | "stale";
    observed_at: string | null;
    age_seconds: number | null;
  } | null;
  blocked_attempts: number;
  needs_review: number;
  reachable: boolean;
  reason: string | null;
  observed_at: string | null;
  counts: Record<string, number>;
  watching: {
    dispatch_id: string;
    worker_state: string;
    age_seconds: number;
    eligible_in_seconds: number;
    eligible: boolean;
  }[];
  last_release: {
    dispatch_id: string;
    state: string;
    observed_at: string;
  } | null;
};

/** Orca remains the sole terminal owner. No OS process-name termination. */
export function OrcaWorkerLifecycleCard() {
  const [ticket, setTicket] = useState("");
  const [report, setReport] = useState<OrcaWorkerLifecycleReport | null>(null);
  const [error, setError] = useState("");
  const [working, setWorking] = useState(false);

  useEffect(() => {
    let discarded = false;
    void fetch("/studio/terminal-access").then(async (response) => {
      if (!response.ok) throw Error("Local session unavailable");
      return response.json() as Promise<{token: string}>;
    }).then(({token}) => {
      if (!discarded) setTicket(token);
    }).catch(() => {
      if (!discarded) setError("Local operator session unavailable");
    });
    return () => { discarded = true; };
  }, []);

  const read = useCallback(async (scan = false) => {
    if (!ticket) return;
    if (scan) setWorking(true);
    try {
      const response = await fetch(
        "/studio/orca/worker-reaper" + (scan ? "/scan" : ""),
        {
          method: scan ? "POST" : "GET",
          headers: { "X-RoAgent-Terminal-Key": ticket },
        },
      );
      if (!response.ok) throw Error("Orca worker lifecycle state unavailable");
      setReport(await response.json() as OrcaWorkerLifecycleReport);
      setError("");
    } catch {
      setError("Could not read Orca worker state; no terminal action was inferred.");
    } finally {
      setWorking(false);
    }
  }, [ticket]);

  useEffect(() => {
    if (!ticket) return;
    void read();
    const timer = window.setInterval(() => { void read(); }, 60000);
    return () => window.clearInterval(timer);
  }, [ticket, read]);

  const count = (state: string) => report?.counts[state] ?? 0;
  const blockedCount = count("release_unknown") + count("release_pending");

  return (
    <section className="workbench-worker-lifecycle" aria-label="Orca 受监督工作进程生命周期">
      <div className="workbench-worker-lifecycle-heading">
        <span className="workbench-worker-icon"><ShieldCheck size={18} aria-hidden="true" /></span>
        <div>
          <strong>智能体生命周期</strong>
          <small>Orca 原生资源账本 · 只管理已证明归属的 CLI 终端</small>
        </div>
        <div className="workbench-worker-lifecycle-actions">
          <span className={report?.reachable ? "worker-connected" : "worker-offline"}>
            {report?.reachable ? "Orca 已连接" : "Orca 未连接"}
          </span>
          <button type="button" aria-label="Scan Orca worker lifecycle"
            title="Verify ownership; release only proven reclaimable workers after five minutes"
            disabled={!ticket || working}
            onClick={() => void read(true)}>
            <RefreshCw size={15} className={working ? "worker-spinning" : ""} aria-hidden="true" />
            检查
          </button>
        </div>
      </div>
      <div className="workbench-worker-stats">
        <div><span className="worker-stat-dot active" /><strong>{report?.reachable ? count("active") : "—"}</strong><small>运行中 · 受保护</small></div>
        <div><span className="worker-stat-dot reclaimable" /><strong>{report?.reachable ? count("reclaimable") : "—"}</strong><small>可回收</small></div>
        <div><span className="worker-stat-dot retained" /><strong>{report?.reachable ? count("retained") : "—"}</strong><small>显式保留</small></div>
        <div><span className="worker-stat-dot uncertain" /><strong>{report?.reachable ? blockedCount : "—"}</strong><small>结果不确定 · 待检查</small></div>
      </div>
      {report?.standalone_monitor?.state === "recent" ? (
        <p className="workbench-worker-service-status">
          独立后台服务最近 {report.standalone_monitor.age_seconds ?? 0} 秒上报状态；
          心跳不代表进程已确认退出。
        </p>
      ) : null}
      {report?.standalone_monitor?.state === "stale" ? (
        <p className="workbench-worker-error" role="status">
          后台监控心跳已过期，请检查 Windows 计划任务状态。
        </p>
      ) : null}
      {report && report.needs_review > 0 ? (
        <p className="workbench-worker-warning" role="status">
          {report.needs_review} 条释放记录需要人工检查；
          已发起的 {report.blocked_attempts} 个 Dispatch 已被持久保护，禁止自动重试。
        </p>
      ) : null}
      {error ? <p className="workbench-worker-error" role="status">{error}</p> : null}
      {report?.reason && !report.reachable ? (
        <p className="workbench-worker-help">
          Orca Runtime 不可达（{report.reason}）；本次没有关闭任何终端。
        </p>
      ) : null}
      {report?.watching.length ? (
        <div className="worker-watch-list">
          {report.watching.slice(0, 5).map((worker) => (
            <div key={worker.dispatch_id} className="worker-watch-row">
              <TimerReset size={14} aria-hidden="true" />
              <code title={worker.dispatch_id}>{worker.dispatch_id}</code>
              <span>{worker.worker_state}</span>
              <strong>{worker.eligible_in_seconds
                ? worker.eligible_in_seconds + " 秒" : "等待最终复核"}</strong>
            </div>
          ))}
        </div>
      ) : null}
      {report?.last_release ? (
        <p className="workbench-worker-release">
          <Activity size={14} aria-hidden="true" />
          最近清理：{report.last_release.state} · {report.last_release.dispatch_id}
        </p>
      ) : null}
      <p className="workbench-worker-help">
        仅在任务完成、终端归属明确且稳定观察满 5 分钟后，请求 Orca 原生释放。
        运行中的智能体、人工确认门、保留终端和独立 CLI 均不自动终止。
        {report?.enabled ? "" : " 当前服务实例未启用后台扫描。"}
      </p>
    </section>
  );
}
