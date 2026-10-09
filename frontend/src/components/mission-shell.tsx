import type { ReactNode } from "react";
import {
  Activity,
  LayoutDashboard,
  ListTodo,
  Package,
  RadioTower,
  RefreshCw,
  Target,
} from "lucide-react";

import { shellCopy, type BilingualCopy } from "../ui-copy";
import { runtimeHealthState } from "../runtime-health";
import { BilingualLabel } from "./bilingual-label";

export type WorkspaceKey =
  | "overview"
  | "goals"
  | "tasks"
  | "artifacts"
  | "channels"
  | "events";

type IconName =
  | "overview"
  | "goal"
  | "task"
  | "artifact"
  | "channel"
  | "event";

const navItems: Array<{
  key: WorkspaceKey;
  label: BilingualCopy;
  description: BilingualCopy;
  icon: IconName;
}> = [
  {
    key: "overview",
    label: shellCopy.nav.overview.label,
    description: shellCopy.nav.overview.description,
    icon: "overview",
  },
  {
    key: "goals",
    label: shellCopy.nav.goals.label,
    description: shellCopy.nav.goals.description,
    icon: "goal",
  },
  {
    key: "tasks",
    label: shellCopy.nav.tasks.label,
    description: shellCopy.nav.tasks.description,
    icon: "task",
  },
  {
    key: "artifacts",
    label: shellCopy.nav.artifacts.label,
    description: shellCopy.nav.artifacts.description,
    icon: "artifact",
  },
  {
    key: "channels",
    label: shellCopy.nav.channels.label,
    description: shellCopy.nav.channels.description,
    icon: "channel",
  },
  {
    key: "events",
    label: shellCopy.nav.events.label,
    description: shellCopy.nav.events.description,
    icon: "event",
  },
];

const navIcons = {
  overview: LayoutDashboard,
  goal: Target,
  task: ListTodo,
  artifact: Package,
  channel: RadioTower,
  event: Activity,
} satisfies Record<IconName, typeof LayoutDashboard>;

function Icon({ name }: { name: IconName }) {
  const Component = navIcons[name];
  return <Component aria-hidden="true" focusable="false" strokeWidth={1.8} />;
}

export function MissionShell({
  activeView,
  onViewChange,
  health,
  inspector,
  onRefresh,
  refreshDisabled,
  isRefreshing,
  children,
}: {
  activeView: WorkspaceKey;
  onViewChange: (view: WorkspaceKey) => void;
  health: unknown;
  inspector: ReactNode;
  onRefresh: () => void;
  refreshDisabled: boolean;
  isRefreshing: boolean;
  children: ReactNode;
}) {
  const healthState = runtimeHealthState(health);
  const title = shellCopy.nav[activeView];

  return (
    <div className="mission-shell">
      <aside className="mission-sidebar">
        <div className="mission-brand">
          <div className="mission-mark" aria-hidden="true">
            R
          </div>
          <div>
            <strong>RoAgent</strong>
            <span>本地智能体控制平面 · Local control plane</span>
          </div>
        </div>

        <nav className="mission-nav" aria-label="Mission Control / 任务控制台">
          <p className="mission-nav-label">
            <BilingualLabel copy={shellCopy.workspace} compact />
          </p>
          {navItems.map((item) => (
            <button
              className={activeView === item.key ? "mission-nav-item active" : "mission-nav-item"}
              key={item.key}
              onClick={() => onViewChange(item.key)}
              aria-current={activeView === item.key ? "page" : undefined}
              type="button"
            >
              <span className="mission-nav-icon">
                <Icon name={item.icon} />
              </span>
              <span className="mission-nav-copy">
                <strong>
                  <BilingualLabel copy={item.label} />
                </strong>
                <small>
                  <BilingualLabel copy={item.description} compact />
                </small>
              </span>
            </button>
          ))}
        </nav>

        <div className="mission-sidebar-footer">
          <span className={healthState === "ready" ? "runtime-dot ready" : healthState === "unavailable" ? "runtime-dot down" : "runtime-dot"} />
          <div>
            <strong>
              <BilingualLabel copy={shellCopy.localRuntime} />
            </strong>
            <span>
              <BilingualLabel
                compact
                copy={
                  healthState === "ready"
                    ? shellCopy.ready
                    : healthState === "unavailable"
                      ? shellCopy.unavailable
                      : shellCopy.connecting
                }
              />
            </span>
          </div>
        </div>
      </aside>

      <section className="mission-workspace">
        <header className="mission-topbar">
          <div>
            <p>
              <BilingualLabel copy={title.eyebrow} compact />
            </p>
            <h1>
              <BilingualLabel copy={title.label} />
            </h1>
          </div>
          <div className="mission-topbar-actions">
            <button
              className="runtime-refresh-button"
              type="button"
              disabled={refreshDisabled || isRefreshing}
              onClick={onRefresh}
            >
              <RefreshCw aria-hidden="true" className={isRefreshing ? "refresh-spinning" : undefined} size={14} strokeWidth={1.8} />
              <BilingualLabel
                compact
                copy={
                  isRefreshing
                    ? shellCopy.refreshingRuntime
                    : shellCopy.refreshRuntime
                }
              />
            </button>
            <div className={healthState === "ready" ? "runtime-chip ready" : healthState === "unavailable" ? "runtime-chip down" : "runtime-chip"}>
              <span />
              <BilingualLabel
                compact
                copy={
                  healthState === "ready"
                    ? shellCopy.runtimeReady
                    : healthState === "unavailable"
                      ? shellCopy.runtimeUnavailable
                      : shellCopy.checkingRuntime
                }
              />
            </div>
          </div>
        </header>

        <div className="mission-canvas">{children}</div>
      </section>

      <aside className="mission-inspector">
        <div className="mission-inspector-header">
          <div>
            <p>
              <BilingualLabel copy={shellCopy.inspector} compact />
            </p>
            <h2>
              <BilingualLabel copy={shellCopy.authoritativeState} />
            </h2>
          </div>
          <span>Runtime Core</span>
        </div>
        <div className="mission-inspector-body">{inspector}</div>
      </aside>
    </div>
  );
}
