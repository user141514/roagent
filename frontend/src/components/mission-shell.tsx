import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  Activity, ArrowLeft, ChevronRight, LayoutDashboard, ListTodo, Menu, Moon,
  Package, PanelRightOpen, RadioTower, RefreshCw, Sun, Target, Workflow, X,
} from "lucide-react";

import { shellCopy } from "../ui-copy";
import { runtimeHealthState } from "../runtime-health";
import { WatercolorMark } from "./watercolor-mark";

export type WorkspaceKey =
  | "overview" | "goals" | "tasks" | "workbench"
  | "artifacts" | "channels" | "events";

const navIcons = {
  overview: LayoutDashboard,
  tasks: ListTodo,
  workbench: Workflow,
  goals: Target,
  artifacts: Package,
  channels: RadioTower,
  events: Activity,
} as const;

const navGroups: ReadonlyArray<{
  label: string;
  english: string;
  items: readonly WorkspaceKey[];
}> = [
  { label: "工作", english: "WORK", items: ["overview", "tasks", "workbench"] },
  { label: "资源", english: "RESOURCES", items: ["goals", "artifacts"] },
  { label: "诊断", english: "DIAGNOSTICS", items: ["channels", "events"] },
];

export function MissionShell({
  activeView, onViewChange, health, inspector, onRefresh, refreshDisabled,
  isRefreshing, onExitStudio, children,
}: {
  activeView: WorkspaceKey;
  onViewChange: (view: WorkspaceKey) => void;
  health: unknown;
  inspector: ReactNode;
  onRefresh: () => void;
  refreshDisabled: boolean;
  isRefreshing: boolean;
  onExitStudio?: () => void;
  children: ReactNode;
}) {
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const [navOpen, setNavOpen] = useState(false);
  const inspectorRef = useRef<HTMLDialogElement>(null);
  const inspectorTrigger = useRef<HTMLButtonElement>(null);
  const canvasRef = useRef<HTMLDivElement>(null);
  const healthState = runtimeHealthState(health);
  const title = shellCopy.nav[activeView];
  const [appearance, setAppearance] = useState<"light" | "dark">(() => {
    try {
      const saved = window.localStorage.getItem("roagent.appearance");
      if (saved === "light" || saved === "dark") return saved;
    } catch { /* Presentation state is optional. */ }
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  });

  useEffect(() => {
    document.documentElement.dataset.roTheme = appearance;
    try { window.localStorage.setItem("roagent.appearance", appearance); }
    catch { /* Theme works without local storage. */ }
  }, [appearance]);

  useEffect(() => {
    if (canvasRef.current) canvasRef.current.scrollTop = 0;
  }, [activeView]);

  useEffect(() => {
    const target = inspectorRef.current;
    if (!target) return;
    if (inspectorOpen && !target.open) target.showModal();
    if (!inspectorOpen && target.open) target.close();
    return () => { if (target.open) target.close(); };
  }, [inspectorOpen]);

  useEffect(() => {
    if (!navOpen) return;
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setNavOpen(false);
    };
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [navOpen]);

  function navigate(view: WorkspaceKey) {
    setInspectorOpen(false);
    setNavOpen(false);
    onViewChange(view);
  }

  const status = healthState === "ready" ? shellCopy.ready :
    healthState === "unavailable" ? shellCopy.unavailable : shellCopy.connecting;
  const appearanceCopy = appearance === "dark" ? shellCopy.switchToLight : shellCopy.switchToDark;

  return (
    <div className={"mission-shell console-rebuilt" + (navOpen ? " console-nav-open" : "")}>
      {navOpen ? (
        <button type="button" className="console-nav-scrim"
          aria-label="关闭控制台导航" onClick={() => setNavOpen(false)} />
      ) : null}

      <aside className="mission-sidebar" aria-label="高级控制台侧边栏">
        <div className="mission-brand">
          <WatercolorMark size={39} />
          <div className="console-brand-copy">
            <strong>RoAgent</strong>
            <span>Control Console</span>
          </div>
          <button type="button" className="console-nav-close" aria-label="关闭控制台导航"
            onClick={() => setNavOpen(false)}>
            <X size={18} aria-hidden="true" />
          </button>
        </div>
        <nav className="mission-nav" aria-label="高级控制台导航">
          {navGroups.map((group) => (
            <section className="console-nav-group" key={group.label} aria-label={group.label}>
              <p className="console-nav-group-label">
                {group.label}<span aria-hidden="true">{group.english}</span>
              </p>
              {group.items.map((key) => {
                const Icon = navIcons[key];
                const item = shellCopy.nav[key];
                return (
                  <button type="button" key={key} data-view={key}
                    className={activeView === key ? "mission-nav-item active" : "mission-nav-item"}
                    onClick={() => navigate(key)}
                    aria-current={activeView === key ? "page" : undefined}>
                    <span className="mission-nav-icon">
                      <Icon size={17} strokeWidth={1.75} aria-hidden="true" />
                    </span>
                    <span className="mission-nav-copy">
                      <strong>{item.label.zh}</strong>
                      <small>{item.label.en}</small>
                    </span>
                    {activeView === key ? <span className="console-nav-current" aria-hidden="true" /> : null}
                  </button>
                );
              })}
            </section>
          ))}
        </nav>
        <div className="mission-sidebar-footer" role="status">
          <span className={"runtime-dot" + (healthState === "ready" ? " ready" :
            healthState === "unavailable" ? " down" : "")} />
          <div>
            <strong>Runtime Core</strong>
            <span>{status.zh} · {status.en}</span>
          </div>
        </div>
      </aside>

      <main className="mission-workspace">
        <header className="mission-topbar">
          <div className="console-topbar-heading">
            <button type="button" className="console-menu-button"
              aria-label="打开控制台导航" aria-expanded={navOpen}
              onClick={() => setNavOpen(true)}>
              <Menu size={19} aria-hidden="true" />
            </button>
            <div>
              <div className="console-breadcrumb">
                <span>高级控制台</span>
                <ChevronRight size={12} aria-hidden="true" />
                <span>{title.label.zh}</span>
              </div>
              <h1>{title.label.zh}<span>{title.label.en}</span></h1>
            </div>
          </div>
          <div className="mission-topbar-actions">
            <span className={"console-runtime-status " + healthState} role="status">
              <span aria-hidden="true" />{status.zh}
            </span>
            <button type="button" className="console-toolbar-button" ref={inspectorTrigger}
              aria-label="打开状态检查器" aria-expanded={inspectorOpen}
              onClick={() => setInspectorOpen(true)} title="查看 Runtime 状态快照">
              <PanelRightOpen size={17} aria-hidden="true" />
              <span>检查器</span>
            </button>
            <button type="button" className="console-toolbar-button" aria-label="刷新运行时"
              disabled={refreshDisabled || isRefreshing} onClick={onRefresh}
              title={isRefreshing ? "刷新中" : "刷新运行时"}>
              <RefreshCw size={16} aria-hidden="true"
                className={isRefreshing ? "refresh-spinning" : undefined} />
              <span>{isRefreshing ? "刷新中" : "刷新"}</span>
            </button>
            <button type="button" className="console-toolbar-button console-theme-button"
              aria-label={appearanceCopy.zh}
              title={appearanceCopy.zh} aria-pressed={appearance === "dark"}
              onClick={() => setAppearance((value) => value === "dark" ? "light" : "dark")}>
              {appearance === "dark" ? <Sun size={17} aria-hidden="true" /> :
                <Moon size={17} aria-hidden="true" />}
            </button>
            {onExitStudio ? (
              <button type="button" className="console-return-button" aria-label="返回 Studio"
                onClick={onExitStudio}>
                <ArrowLeft size={16} aria-hidden="true" />
                <span>返回 Studio</span>
              </button>
            ) : null}
          </div>
        </header>
        <div className="mission-canvas" ref={canvasRef} id="console-content" role="region"
          aria-label={title.label.zh} tabIndex={0}>
          {children}
        </div>
      </main>

      <dialog ref={inspectorRef} className="console-inspector-dialog"
        aria-labelledby="console-inspector-title"
        onCancel={(event) => { event.preventDefault(); setInspectorOpen(false); }}
        onClose={() => { setInspectorOpen(false); inspectorTrigger.current?.focus(); }}
        onClick={(event) => { if (event.target === event.currentTarget) setInspectorOpen(false); }}>
        <header className="console-inspector-header">
          <div>
            <span>RUNTIME / INSPECTOR</span>
            <h2 id="console-inspector-title">状态检查器</h2>
            <p>{title.label.zh} · 当前投影</p>
          </div>
          <button type="button" aria-label="关闭状态检查器" onClick={() => setInspectorOpen(false)}>
            <X size={18} aria-hidden="true" />
          </button>
        </header>
        <div className="console-inspector-content" role="region" aria-label="状态快照" tabIndex={0}>
          {inspector}
        </div>
      </dialog>
    </div>
  );
}
