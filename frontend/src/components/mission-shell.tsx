import type { ReactNode } from "react";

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
  label: string;
  description: string;
  icon: IconName;
}> = [
  {
    key: "overview",
    label: "Overview",
    description: "Runtime at a glance",
    icon: "overview",
  },
  {
    key: "goals",
    label: "Goals",
    description: "Intent and acceptance",
    icon: "goal",
  },
  {
    key: "tasks",
    label: "Tasks",
    description: "Execution and recovery",
    icon: "task",
  },
  {
    key: "artifacts",
    label: "Artifacts",
    description: "Durable output references",
    icon: "artifact",
  },
  {
    key: "channels",
    label: "Channels",
    description: "Topics and deliveries",
    icon: "channel",
  },
  {
    key: "events",
    label: "Events",
    description: "Runtime history",
    icon: "event",
  },
];

const viewTitles: Record<WorkspaceKey, { eyebrow: string; title: string }> = {
  overview: { eyebrow: "Mission Control", title: "Overview" },
  goals: { eyebrow: "Intent", title: "Goals" },
  tasks: { eyebrow: "Execution", title: "Tasks" },
  artifacts: { eyebrow: "Outputs", title: "Artifacts" },
  channels: { eyebrow: "Messaging", title: "Channels" },
  events: { eyebrow: "Diagnostics", title: "Events" },
};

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

function runtimeReady(value: unknown): boolean | null {
  if (!value || typeof value !== "object" || !("ready" in value)) {
    return null;
  }
  return (value as { ready?: unknown }).ready === true;
}

export function MissionShell({
  activeView,
  onViewChange,
  health,
  inspector,
  children,
}: {
  activeView: WorkspaceKey;
  onViewChange: (view: WorkspaceKey) => void;
  health: unknown;
  inspector: ReactNode;
  children: ReactNode;
}) {
  const ready = runtimeReady(health);
  const title = viewTitles[activeView];

  return (
    <div className="mission-shell">
      <aside className="mission-sidebar">
        <div className="mission-brand">
          <div className="mission-mark" aria-hidden="true">
            R
          </div>
          <div>
            <strong>RoAgent</strong>
            <span>local control plane</span>
          </div>
        </div>

        <nav className="mission-nav" aria-label="Mission Control">
          <p className="mission-nav-label">Workspace</p>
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
                <strong>{item.label}</strong>
                <small>{item.description}</small>
              </span>
            </button>
          ))}
        </nav>

        <div className="mission-sidebar-footer">
          <span className={ready === true ? "runtime-dot ready" : ready === false ? "runtime-dot down" : "runtime-dot"} />
          <div>
            <strong>Local Runtime</strong>
            <span>{ready === true ? "Ready" : ready === false ? "Unavailable" : "Connecting"}</span>
          </div>
        </div>
      </aside>

      <section className="mission-workspace">
        <header className="mission-topbar">
          <div>
            <p>{title.eyebrow}</p>
            <h1>{title.title}</h1>
          </div>
          <div className={ready === true ? "runtime-chip ready" : ready === false ? "runtime-chip down" : "runtime-chip"}>
            <span />
            {ready === true ? "Runtime ready" : ready === false ? "Runtime unavailable" : "Checking runtime"}
          </div>
        </header>

        <div className="mission-canvas">{children}</div>
      </section>

      <aside className="mission-inspector">
        <div className="mission-inspector-header">
          <div>
            <p>Inspector</p>
            <h2>Authoritative state</h2>
          </div>
          <span>Runtime Core</span>
        </div>
        <div className="mission-inspector-body">{inspector}</div>
      </aside>
    </div>
  );
}
