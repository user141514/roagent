import type { ReactNode } from "react";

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

function Icon({ name }: { name: IconName }) {
  if (name === "overview") {
    return (
      <svg aria-hidden="true" viewBox="0 0 24 24">
        <rect height="6" rx="1.5" width="6" x="3" y="3" />
        <rect height="6" rx="1.5" width="6" x="15" y="3" />
        <rect height="6" rx="1.5" width="6" x="3" y="15" />
        <rect height="6" rx="1.5" width="6" x="15" y="15" />
      </svg>
    );
  }

  if (name === "goal") {
    return (
      <svg aria-hidden="true" viewBox="0 0 24 24">
        <circle cx="12" cy="12" r="8" />
        <circle cx="12" cy="12" r="3" />
        <path d="m14.2 9.8 5-5" />
      </svg>
    );
  }

  if (name === "task") {
    return (
      <svg aria-hidden="true" viewBox="0 0 24 24">
        <rect height="16" rx="2" width="16" x="4" y="4" />
        <path d="m8 12 2.4 2.4L16.5 8.5" />
      </svg>
    );
  }

  if (name === "artifact") {
    return (
      <svg aria-hidden="true" viewBox="0 0 24 24">
        <path d="M6 3.5h8l4 4V20a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V4.5a1 1 0 0 1 1-1Z" />
        <path d="M14 3.5V8h4" />
        <path d="M8 13h7M8 17h5" />
      </svg>
    );
  }

  if (name === "channel") {
    return (
      <svg aria-hidden="true" viewBox="0 0 24 24">
        <circle cx="6" cy="12" r="2.5" />
        <circle cx="18" cy="6" r="2.5" />
        <circle cx="18" cy="18" r="2.5" />
        <path d="m8.2 10.9 7.5-3.8M8.2 13.1l7.5 3.8" />
      </svg>
    );
  }

  return (
    <svg aria-hidden="true" viewBox="0 0 24 24">
      <path d="M5 5v14h14" />
      <path d="M8 15.5 11 12l2.5 2 4.5-6" />
    </svg>
  );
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
