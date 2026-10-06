import { FormEvent, useEffect, useMemo, useState } from "react";

import { createRuntimeClient } from "./runtime-client/client";
import type { components } from "./runtime-client/schema";

type TaskView = components["schemas"]["TaskView"];
type EventView = components["schemas"]["EventView"];

function JsonBlock({ value }: { value: unknown }) {
  return <pre>{JSON.stringify(value, null, 2)}</pre>;
}

export function App() {
  const client = useMemo(() => createRuntimeClient(window.location.origin), []);
  const [health, setHealth] = useState<unknown>({ status: "loading" });
  const [taskId, setTaskId] = useState("");
  const [task, setTask] = useState<TaskView | null>(null);
  const [taskError, setTaskError] = useState("");
  const [aggregateId, setAggregateId] = useState("");
  const [events, setEvents] = useState<EventView[]>([]);
  const [eventsError, setEventsError] = useState("");

  useEffect(() => {
    void (async () => {
      const { data, error } = await client.GET("/health");
      setHealth(error ?? data ?? { status: "unavailable" });
    })();
  }, [client]);

  async function lookupTask(event: FormEvent) {
    event.preventDefault();
    setTaskError("");
    setTask(null);

    const id = taskId.trim();
    if (!id) {
      setTaskError("Enter a task id.");
      return;
    }

    const { data, error } = await client.GET("/tasks/{task_id}", {
      params: { path: { task_id: id } },
    });
    if (error) {
      setTaskError(JSON.stringify(error));
      return;
    }
    setTask(data ?? null);
  }

  async function loadEvents(event: FormEvent) {
    event.preventDefault();
    setEventsError("");

    const aggregate = aggregateId.trim();
    const { data, error } = await client.GET("/events", {
      params: {
        query: aggregate ? { aggregate_id: aggregate } : {},
      },
    });
    if (error) {
      setEventsError(JSON.stringify(error));
      setEvents([]);
      return;
    }
    setEvents(data ?? []);
  }

  return (
    <main>
      <header>
        <p className="eyebrow">RoAgent Runtime V1</p>
        <h1>Runtime Inspector</h1>
        <p className="subtitle">
          Read-only view over the authoritative Runtime Core.
        </p>
      </header>

      <section>
        <h2>Health</h2>
        <JsonBlock value={health} />
      </section>

      <section>
        <h2>Task</h2>
        <form onSubmit={lookupTask}>
          <input
            aria-label="Task id"
            value={taskId}
            onChange={(event) => setTaskId(event.target.value)}
            placeholder="task_..."
          />
          <button type="submit">Inspect task</button>
        </form>
        {taskError ? <p className="error">{taskError}</p> : null}
        {task ? <JsonBlock value={task} /> : null}
      </section>

      <section>
        <h2>Event history</h2>
        <form onSubmit={loadEvents}>
          <input
            aria-label="Aggregate id"
            value={aggregateId}
            onChange={(event) => setAggregateId(event.target.value)}
            placeholder="Optional aggregate id"
          />
          <button type="submit">Load events</button>
        </form>
        {eventsError ? <p className="error">{eventsError}</p> : null}
        <JsonBlock value={events} />
      </section>
    </main>
  );
}
