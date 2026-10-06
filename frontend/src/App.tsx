import { FormEvent, useEffect, useMemo, useState } from "react";

import { createRuntimeClient } from "./runtime-client/client";
import type { components } from "./runtime-client/schema";

type GoalView = components["schemas"]["GoalView"];
type ArtifactView = components["schemas"]["ArtifactView"];
type TaskView = components["schemas"]["TaskView"];
type EventView = components["schemas"]["EventView"];
type CommandReceiptView = components["schemas"]["CommandReceiptView"];
type TopicView = components["schemas"]["TopicView"];
type TopicSubscriptionView = components["schemas"]["TopicSubscriptionView"];
type TopicMessageView = components["schemas"]["TopicMessageView"];
type TopicDeliveryView = components["schemas"]["TopicDeliveryView"];
type TopicDeadlineView = components["schemas"]["TopicDeadlineView"];
type ChannelReliability = components["schemas"]["ChannelReliability"];
type ChannelDurability = components["schemas"]["ChannelDurability"];
type ChannelHistory = components["schemas"]["ChannelHistory"];

function JsonBlock({ value }: { value: unknown }) {
  return <pre>{JSON.stringify(value, null, 2)}</pre>;
}

function errorText(error: unknown) {
  return typeof error === "string" ? error : JSON.stringify(error);
}

function parseObjectJson(value: string): Record<string, unknown> {
  const parsed: unknown = JSON.parse(value);
  if (!parsed || Array.isArray(parsed) || typeof parsed !== "object") {
    throw new Error("Payload must be a JSON object.");
  }
  return parsed as Record<string, unknown>;
}

export function App() {
  const client = useMemo(() => createRuntimeClient(window.location.origin), []);
  const [health, setHealth] = useState<unknown>({ status: "loading" });

  const [goalTitle, setGoalTitle] = useState("Ship reliable local agent runtime");
  const [goalAcceptanceCriteria, setGoalAcceptanceCriteria] = useState(
    "The intended outcome is explicit and Tasks can bind to it.",
  );
  const [goalId, setGoalId] = useState("");
  const [goal, setGoal] = useState<GoalView | null>(null);
  const [goalTasks, setGoalTasks] = useState<TaskView[]>([]);
  const [goalMutation, setGoalMutation] =
    useState<CommandReceiptView | null>(null);
  const [goalError, setGoalError] = useState("");

  const [taskId, setTaskId] = useState("");
  const [task, setTask] = useState<TaskView | null>(null);
  const [taskError, setTaskError] = useState("");
  const [taskActionMessage, setTaskActionMessage] = useState("");
  const [reconcileReason, setReconcileReason] = useState("");
  const [reconcileConfirmed, setReconcileConfirmed] = useState(false);

  const [artifactTaskId, setArtifactTaskId] = useState("");
  const [artifactName, setArtifactName] = useState("report.md");
  const [artifactKind, setArtifactKind] = useState("file");
  const [artifactLocator, setArtifactLocator] = useState("E:/worktree/report.md");
  const [artifactId, setArtifactId] = useState("");
  const [artifact, setArtifact] = useState<ArtifactView | null>(null);
  const [taskArtifacts, setTaskArtifacts] = useState<ArtifactView[]>([]);
  const [artifactMutation, setArtifactMutation] =
    useState<CommandReceiptView | null>(null);
  const [artifactError, setArtifactError] = useState("");

  const [aggregateId, setAggregateId] = useState("");
  const [events, setEvents] = useState<EventView[]>([]);
  const [eventsError, setEventsError] = useState("");

  const [topicName, setTopicName] = useState("review.verdict");
  const [payloadSchema, setPayloadSchema] = useState("review.verdict/v1");
  const [reliability, setReliability] =
    useState<ChannelReliability>("reliable");
  const [durability, setDurability] =
    useState<ChannelDurability>("retained");
  const [history, setHistory] = useState<ChannelHistory>("keep_all");
  const [depth, setDepth] = useState("10");

  const [topicId, setTopicId] = useState("");
  const [topic, setTopic] = useState<TopicView | null>(null);
  const [subscriptions, setSubscriptions] = useState<TopicSubscriptionView[]>(
    [],
  );
  const [retained, setRetained] = useState<TopicMessageView[]>([]);
  const [deadline, setDeadline] = useState<TopicDeadlineView | null>(null);
  const [topicMutation, setTopicMutation] =
    useState<CommandReceiptView | null>(null);
  const [topicError, setTopicError] = useState("");

  const [subscriberAgentId, setSubscriberAgentId] = useState("");
  const [publishPayload, setPublishPayload] = useState(
    '{"decision":"PASS"}',
  );

  const [pendingAgentId, setPendingAgentId] = useState("");
  const [pendingDeliveries, setPendingDeliveries] = useState<
    TopicDeliveryView[]
  >([]);
  const [deliveryError, setDeliveryError] = useState("");

  useEffect(() => {
    void (async () => {
      const { data, error } = await client.GET("/health");
      setHealth(error ?? data ?? { status: "unavailable" });
    })();
  }, [client]);

  async function loadGoal(id: string) {
    setGoalError("");

    const [goalResponse, tasksResponse] = await Promise.all([
      client.GET("/goals/{goal_id}", {
        params: { path: { goal_id: id } },
      }),
      client.GET("/goals/{goal_id}/tasks", {
        params: { path: { goal_id: id } },
      }),
    ]);

    const error = goalResponse.error ?? tasksResponse.error;
    if (error) {
      setGoalError(errorText(error));
      setGoal(null);
      setGoalTasks([]);
      return;
    }

    setGoal(goalResponse.data ?? null);
    setGoalTasks(tasksResponse.data ?? []);
  }

  async function createGoal(event: FormEvent) {
    event.preventDefault();
    setGoalError("");
    setGoalMutation(null);

    const title = goalTitle.trim();
    const acceptanceCriteria = goalAcceptanceCriteria.trim();
    if (!title || !acceptanceCriteria) {
      setGoalError("Goal title and acceptance criteria are required.");
      return;
    }

    const { data, error } = await client.POST("/goals", {
      body: {
        title,
        acceptance_criteria: acceptanceCriteria,
      },
    });
    if (error) {
      setGoalError(errorText(error));
      return;
    }

    setGoalMutation(data ?? null);
    const createdId = data?.result.goal_id;
    if (typeof createdId === "string") {
      setGoalId(createdId);
      await loadGoal(createdId);
    }
  }

  async function inspectGoal(event: FormEvent) {
    event.preventDefault();
    const id = goalId.trim();
    if (!id) {
      setGoalError("Enter a goal id.");
      return;
    }
    await loadGoal(id);
  }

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
      setTaskError(errorText(error));
      return;
    }
    setTask(data ?? null);
    setReconcileReason("");
    setReconcileConfirmed(false);
  }

  async function runTask() {
    if (!task) {
      return;
    }
    setTaskError("");
    setTaskActionMessage("Run request in progress. Cancel remains available.");

    const { data, error } = await client.POST("/tasks/{task_id}/run", {
      params: { path: { task_id: task.task_id } },
    });
    if (error) {
      setTaskError(errorText(error));
      setTaskActionMessage("");
      return;
    }
    setTask(data ?? null);
    setTaskActionMessage("Run request completed.");
  }

  async function cancelTask() {
    if (!task) {
      return;
    }
    setTaskError("");
    setTaskActionMessage("Cancel request in progress.");

    const { data, error } = await client.POST("/tasks/{task_id}/cancel", {
      params: { path: { task_id: task.task_id } },
    });
    if (error) {
      setTaskError(errorText(error));
      setTaskActionMessage("");
      return;
    }
    setTask(data ?? null);
    setTaskActionMessage("Cancel request completed.");
  }

  async function reconcileTask(event: FormEvent) {
    event.preventDefault();
    if (!task) {
      return;
    }

    if (
      (task.state !== "running" && task.state !== "cancelling") ||
      !task.incarnation_id
    ) {
      setTaskError("Only a running or cancelling task with an active incarnation can be reconciled.");
      return;
    }

    const reason = reconcileReason.trim();
    if (!reconcileConfirmed) {
      setTaskError("Confirm that the external effect is quiescent before reconciling.");
      return;
    }
    if (!reason) {
      setTaskError("Enter why the external effect is known to be quiescent.");
      return;
    }

    setTaskError("");
    setTaskActionMessage("Reconciliation request in progress.");

    const { data, error } = await client.POST("/tasks/{task_id}/reconcile", {
      params: { path: { task_id: task.task_id } },
      body: {
        incarnation_id: task.incarnation_id,
        external_effect_quiescent: true,
        reason,
      },
    });
    if (error) {
      setTaskError(errorText(error));
      setTaskActionMessage("");
      return;
    }

    const refreshed = await client.GET("/tasks/{task_id}", {
      params: { path: { task_id: task.task_id } },
    });
    if (refreshed.error) {
      setTask(data ?? null);
      setTaskError(
        `Reconciliation was accepted, but authoritative refresh failed: ${errorText(
          refreshed.error,
        )}`,
      );
      setTaskActionMessage("");
      return;
    }

    setTask(refreshed.data ?? data ?? null);
    setReconcileReason("");
    setReconcileConfirmed(false);
    setTaskActionMessage("Reconciliation completed and authoritative task state refreshed.");
  }

  async function loadTaskArtifacts(id: string) {
    const { data, error } = await client.GET("/tasks/{task_id}/artifacts", {
      params: { path: { task_id: id } },
    });
    if (error) {
      setArtifactError(errorText(error));
      setTaskArtifacts([]);
      return;
    }
    setTaskArtifacts(data ?? []);
  }

  async function createArtifact(event: FormEvent) {
    event.preventDefault();
    setArtifactError("");
    setArtifactMutation(null);

    const taskId = artifactTaskId.trim();
    const name = artifactName.trim();
    const kind = artifactKind.trim();
    const locator = artifactLocator.trim();
    if (!taskId || !name || !kind || !locator) {
      setArtifactError("Task id, Artifact name, kind and locator are required.");
      return;
    }

    const { data, error } = await client.POST("/artifacts", {
      body: {
        task_id: taskId,
        name,
        kind,
        locator,
      },
    });
    if (error) {
      setArtifactError(errorText(error));
      return;
    }

    setArtifactMutation(data ?? null);
    const createdId = data?.result.artifact_id;
    if (typeof createdId === "string") {
      setArtifactId(createdId);
      const shown = await client.GET("/artifacts/{artifact_id}", {
        params: { path: { artifact_id: createdId } },
      });
      if (shown.error) {
        setArtifactError(errorText(shown.error));
      } else {
        setArtifact(shown.data ?? null);
      }
      await loadTaskArtifacts(taskId);
    }
  }

  async function inspectArtifact(event: FormEvent) {
    event.preventDefault();
    setArtifactError("");

    const id = artifactId.trim();
    if (!id) {
      setArtifactError("Enter an artifact id.");
      return;
    }

    const { data, error } = await client.GET("/artifacts/{artifact_id}", {
      params: { path: { artifact_id: id } },
    });
    if (error) {
      setArtifactError(errorText(error));
      setArtifact(null);
      return;
    }
    setArtifact(data ?? null);
  }

  async function inspectTaskArtifacts(event: FormEvent) {
    event.preventDefault();
    setArtifactError("");

    const id = artifactTaskId.trim();
    if (!id) {
      setArtifactError("Enter a task id.");
      return;
    }
    await loadTaskArtifacts(id);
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
      setEventsError(errorText(error));
      setEvents([]);
      return;
    }
    setEvents(data ?? []);
  }

  async function loadTopic(id: string) {
    setTopicError("");

    const [topicResponse, subscriptionsResponse, retainedResponse, deadlineResponse] =
      await Promise.all([
        client.GET("/topics/{topic_id}", {
          params: { path: { topic_id: id } },
        }),
        client.GET("/topics/{topic_id}/subscriptions", {
          params: { path: { topic_id: id } },
        }),
        client.GET("/topics/{topic_id}/retained", {
          params: { path: { topic_id: id } },
        }),
        client.GET("/topics/{topic_id}/deadline", {
          params: { path: { topic_id: id } },
        }),
      ]);

    const error =
      topicResponse.error ??
      subscriptionsResponse.error ??
      retainedResponse.error ??
      deadlineResponse.error;

    if (error) {
      setTopicError(errorText(error));
      return;
    }

    setTopic(topicResponse.data ?? null);
    setSubscriptions(subscriptionsResponse.data ?? []);
    setRetained(retainedResponse.data ?? []);
    setDeadline(deadlineResponse.data ?? null);
  }

  async function createTopic(event: FormEvent) {
    event.preventDefault();
    setTopicError("");
    setTopicMutation(null);

    const topicDepth = Number(depth);
    if (!Number.isInteger(topicDepth) || topicDepth <= 0) {
      setTopicError("Depth must be a positive integer.");
      return;
    }

    const { data, error } = await client.POST("/topics", {
      body: {
        name: topicName,
        payload_schema: payloadSchema,
        reliability,
        durability,
        history,
        depth: topicDepth,
      },
    });

    if (error) {
      setTopicError(errorText(error));
      return;
    }

    setTopicMutation(data ?? null);
    const createdId = data?.result.topic_id;
    if (typeof createdId === "string") {
      setTopicId(createdId);
      await loadTopic(createdId);
    }
  }

  async function inspectTopic(event: FormEvent) {
    event.preventDefault();
    const id = topicId.trim();
    if (!id) {
      setTopicError("Enter a topic id.");
      return;
    }
    await loadTopic(id);
  }

  async function subscribeTopic(event: FormEvent) {
    event.preventDefault();
    const id = topicId.trim();
    const agentId = subscriberAgentId.trim();
    if (!id || !agentId) {
      setTopicError("Topic id and subscriber agent id are required.");
      return;
    }

    const { data, error } = await client.POST(
      "/topics/{topic_id}/subscriptions",
      {
        params: { path: { topic_id: id } },
        body: { subscriber_agent_id: agentId },
      },
    );
    if (error) {
      setTopicError(errorText(error));
      return;
    }
    setTopicMutation(data ?? null);
    await loadTopic(id);
  }

  async function unsubscribeTopic(subscriptionId: string) {
    const { data, error } = await client.POST(
      "/subscriptions/{subscription_id}/remove",
      {
        params: { path: { subscription_id: subscriptionId } },
        body: {},
      },
    );
    if (error) {
      setTopicError(errorText(error));
      return;
    }
    setTopicMutation(data ?? null);
    if (topicId.trim()) {
      await loadTopic(topicId.trim());
    }
  }

  async function publishTopic(event: FormEvent) {
    event.preventDefault();
    const id = topicId.trim();
    if (!id) {
      setTopicError("Enter a topic id.");
      return;
    }

    let payload: Record<string, unknown>;
    try {
      payload = parseObjectJson(publishPayload);
    } catch (error) {
      setTopicError(error instanceof Error ? error.message : String(error));
      return;
    }

    const { data, error } = await client.POST("/topics/{topic_id}/messages", {
      params: { path: { topic_id: id } },
      body: { payload },
    });
    if (error) {
      setTopicError(errorText(error));
      return;
    }
    setTopicMutation(data ?? null);
    await loadTopic(id);
  }

  async function refreshPending(agentId: string) {
    const { data, error } = await client.GET(
      "/agents/{agent_id}/pending-topic-deliveries",
      {
        params: { path: { agent_id: agentId } },
      },
    );
    if (error) {
      setDeliveryError(errorText(error));
      setPendingDeliveries([]);
      return;
    }
    setDeliveryError("");
    setPendingDeliveries(data ?? []);
  }

  async function loadPending(event: FormEvent) {
    event.preventDefault();
    const agentId = pendingAgentId.trim();
    if (!agentId) {
      setDeliveryError("Enter a subscriber agent id.");
      return;
    }
    await refreshPending(agentId);
  }

  async function acknowledgeDelivery(deliveryId: string) {
    const agentId = pendingAgentId.trim();
    if (!agentId) {
      setDeliveryError("Enter the subscriber agent id that owns this delivery.");
      return;
    }

    const { error } = await client.POST(
      "/topic-deliveries/{delivery_id}/acknowledge",
      {
        params: { path: { delivery_id: deliveryId } },
        body: { subscriber_agent_id: agentId },
      },
    );
    if (error) {
      setDeliveryError(errorText(error));
      return;
    }
    await refreshPending(agentId);
  }

  return (
    <main>
      <header>
        <p className="eyebrow">RoAgent Runtime V1</p>
        <h1>Runtime Inspector</h1>
        <p className="subtitle">
          Operator views and local controls over the authoritative Runtime Core.
        </p>
      </header>

      <section>
        <h2>Health</h2>
        <JsonBlock value={health} />
      </section>

      <section>
        <h2>Goal</h2>
        <p className="hint">
          Goal is durable user intent only. The browser owns no Goal lifecycle,
          completion state, planner, or scheduler.
        </p>

        <h3>Create goal</h3>
        <form className="form-grid" onSubmit={createGoal}>
          <input
            aria-label="Goal title"
            value={goalTitle}
            onChange={(event) => setGoalTitle(event.target.value)}
            placeholder="What should happen?"
          />
          <input
            aria-label="Goal acceptance criteria"
            value={goalAcceptanceCriteria}
            onChange={(event) => setGoalAcceptanceCriteria(event.target.value)}
            placeholder="How will success be recognized?"
          />
          <button type="submit">Create goal</button>
        </form>

        <h3>Inspect goal</h3>
        <form onSubmit={inspectGoal}>
          <input
            aria-label="Goal id"
            value={goalId}
            onChange={(event) => setGoalId(event.target.value)}
            placeholder="goal_..."
          />
          <button type="submit">Inspect goal</button>
        </form>

        {goalError ? <p className="error">{goalError}</p> : null}
        {goalMutation ? (
          <div className="result-block">
            <h3>Last Goal mutation</h3>
            <JsonBlock value={goalMutation} />
          </div>
        ) : null}
        {goal ? (
          <div className="two-column">
            <div>
              <h3>Goal projection</h3>
              <JsonBlock value={goal} />
            </div>
            <div>
              <h3>Goal Tasks</h3>
              {goalTasks.length ? (
                <ul className="plain-list">
                  {goalTasks.map((item) => (
                    <li key={item.task_id}>
                      <span>
                        <code>{item.task_id}</code>
                        <small>{item.title}</small>
                      </span>
                      <code>{item.state}</code>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="hint">No Tasks are bound to this Goal.</p>
              )}
            </div>
          </div>
        ) : null}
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
        {taskActionMessage ? <p className="hint">{taskActionMessage}</p> : null}
        {task ? (
          <>
            <div className="task-actions">
              <button type="button" onClick={() => void runTask()}>
                Run task
              </button>
              <button
                className="secondary"
                type="button"
                onClick={() => void cancelTask()}
              >
                Cancel task
              </button>
            </div>
            {(task.state === "running" || task.state === "cancelling") &&
            task.incarnation_id ? (
              <form className="reconcile-panel" onSubmit={reconcileTask}>
                <div>
                  <strong>Recover stranded execution</strong>
                  <p className="hint">
                    Current state: <code>{task.state}</code>. Incarnation:{" "}
                    <code>{task.incarnation_id}</code>. This cannot mark a task
                    succeeded.
                  </p>
                </div>
                <input
                  aria-label="Reconciliation reason"
                  value={reconcileReason}
                  onChange={(event) => setReconcileReason(event.target.value)}
                  placeholder="Why is the external process known to be stopped?"
                />
                <label className="confirmation">
                  <input
                    type="checkbox"
                    checked={reconcileConfirmed}
                    onChange={(event) =>
                      setReconcileConfirmed(event.target.checked)
                    }
                  />
                  I independently verified that the external effect is
                  quiescent and will no longer mutate the claimed resource.
                </label>
                <button
                  className="danger"
                  type="submit"
                  disabled={!reconcileConfirmed || !reconcileReason.trim()}
                >
                  Reconcile stranded task
                </button>
              </form>
            ) : null}
            <JsonBlock value={task} />
          </>
        ) : null}
      </section>

      <section>
        <h2>Artifact</h2>
        <p className="hint">
          Artifact is a durable output reference only. Registration does not
          prove the locator exists, own the file, or complete the Task.
        </p>

        <h3>Register artifact reference</h3>
        <form className="form-grid" onSubmit={createArtifact}>
          <input
            aria-label="Artifact task id"
            value={artifactTaskId}
            onChange={(event) => setArtifactTaskId(event.target.value)}
            placeholder="task_..."
          />
          <input
            aria-label="Artifact name"
            value={artifactName}
            onChange={(event) => setArtifactName(event.target.value)}
            placeholder="report.md"
          />
          <input
            aria-label="Artifact kind"
            value={artifactKind}
            onChange={(event) => setArtifactKind(event.target.value)}
            placeholder="file"
          />
          <input
            aria-label="Artifact locator"
            value={artifactLocator}
            onChange={(event) => setArtifactLocator(event.target.value)}
            placeholder="E:/worktree/report.md"
          />
          <button type="submit">Register artifact</button>
        </form>

        <div className="two-column">
          <div>
            <h3>Inspect artifact</h3>
            <form onSubmit={inspectArtifact}>
              <input
                aria-label="Artifact id"
                value={artifactId}
                onChange={(event) => setArtifactId(event.target.value)}
                placeholder="artifact_..."
              />
              <button type="submit">Inspect artifact</button>
            </form>
          </div>
          <div>
            <h3>Task Artifacts</h3>
            <form onSubmit={inspectTaskArtifacts}>
              <button type="submit">Load task artifacts</button>
            </form>
          </div>
        </div>

        {artifactError ? <p className="error">{artifactError}</p> : null}
        {artifactMutation ? (
          <div className="result-block">
            <h3>Last Artifact mutation</h3>
            <JsonBlock value={artifactMutation} />
          </div>
        ) : null}
        <div className="two-column">
          <div>
            <h3>Artifact projection</h3>
            {artifact ? (
              <JsonBlock value={artifact} />
            ) : (
              <p className="hint">No Artifact selected.</p>
            )}
          </div>
          <div>
            <h3>Task Artifact references</h3>
            {taskArtifacts.length ? (
              <ul className="plain-list">
                {taskArtifacts.map((item) => (
                  <li key={item.artifact_id}>
                    <span>
                      <code>{item.artifact_id}</code>
                      <small>
                        {item.name} · {item.kind}
                      </small>
                    </span>
                    <code>{item.locator}</code>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="hint">No Artifact references loaded for this Task.</p>
            )}
          </div>
        </div>
      </section>

      <section>
        <h2>Topic / Channel</h2>
        <p className="hint">
          Controls call Runtime Core commands directly; the browser stores no
          delivery truth.
        </p>

        <h3>Create topic</h3>
        <form className="form-grid" onSubmit={createTopic}>
          <input
            aria-label="Topic name"
            value={topicName}
            onChange={(event) => setTopicName(event.target.value)}
            placeholder="review.verdict"
          />
          <input
            aria-label="Payload schema"
            value={payloadSchema}
            onChange={(event) => setPayloadSchema(event.target.value)}
            placeholder="review.verdict/v1"
          />
          <select
            aria-label="Reliability"
            value={reliability}
            onChange={(event) =>
              setReliability(event.target.value as ChannelReliability)
            }
          >
            <option value="reliable">reliable</option>
            <option value="best_effort">best_effort</option>
          </select>
          <select
            aria-label="Durability"
            value={durability}
            onChange={(event) =>
              setDurability(event.target.value as ChannelDurability)
            }
          >
            <option value="retained">retained</option>
            <option value="volatile">volatile</option>
          </select>
          <select
            aria-label="History"
            value={history}
            onChange={(event) =>
              setHistory(event.target.value as ChannelHistory)
            }
          >
            <option value="keep_all">keep_all</option>
            <option value="keep_last">keep_last</option>
          </select>
          <input
            aria-label="History depth"
            inputMode="numeric"
            value={depth}
            onChange={(event) => setDepth(event.target.value)}
            placeholder="10"
          />
          <button type="submit">Create topic</button>
        </form>

        <h3>Inspect topic</h3>
        <form onSubmit={inspectTopic}>
          <input
            aria-label="Topic id"
            value={topicId}
            onChange={(event) => setTopicId(event.target.value)}
            placeholder="topic_..."
          />
          <button type="submit">Load topic</button>
        </form>

        <div className="two-column">
          <div>
            <h3>Subscribe</h3>
            <form onSubmit={subscribeTopic}>
              <input
                aria-label="Subscriber agent id"
                value={subscriberAgentId}
                onChange={(event) => setSubscriberAgentId(event.target.value)}
                placeholder="agent_..."
              />
              <button type="submit">Subscribe</button>
            </form>
          </div>
          <div>
            <h3>Publish</h3>
            <form onSubmit={publishTopic}>
              <input
                aria-label="Publish JSON"
                value={publishPayload}
                onChange={(event) => setPublishPayload(event.target.value)}
                placeholder='{"value":1}'
              />
              <button type="submit">Publish</button>
            </form>
          </div>
        </div>

        {topicError ? <p className="error">{topicError}</p> : null}
        {topicMutation ? (
          <div className="result-block">
            <h3>Last command receipt</h3>
            <JsonBlock value={topicMutation} />
          </div>
        ) : null}

        {topic ? (
          <div className="topic-results">
            <div>
              <h3>Topic</h3>
              <JsonBlock value={topic} />
            </div>
            <div>
              <h3>Deadline</h3>
              <JsonBlock value={deadline} />
            </div>
            <div>
              <h3>Retained messages</h3>
              <JsonBlock value={retained} />
            </div>
            <div>
              <h3>Subscriptions</h3>
              {subscriptions.length ? (
                <ul className="plain-list">
                  {subscriptions.map((subscription) => (
                    <li key={subscription.subscription_id}>
                      <code>{subscription.subscriber_agent_id}</code>
                      <button
                        className="secondary"
                        type="button"
                        onClick={() =>
                          void unsubscribeTopic(subscription.subscription_id)
                        }
                      >
                        Unsubscribe
                      </button>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="hint">No active subscriptions.</p>
              )}
            </div>
          </div>
        ) : null}
      </section>

      <section>
        <h2>Pending Topic deliveries</h2>
        <form onSubmit={loadPending}>
          <input
            aria-label="Pending delivery agent id"
            value={pendingAgentId}
            onChange={(event) => setPendingAgentId(event.target.value)}
            placeholder="agent_..."
          />
          <button type="submit">Load pending</button>
        </form>
        {deliveryError ? <p className="error">{deliveryError}</p> : null}
        {pendingDeliveries.length ? (
          <ul className="plain-list">
            {pendingDeliveries.map((delivery) => (
              <li key={delivery.delivery_id}>
                <span>
                  <code>{delivery.delivery_id}</code>
                  <small>message {delivery.message_id}</small>
                </span>
                <button
                  className="secondary"
                  type="button"
                  onClick={() => void acknowledgeDelivery(delivery.delivery_id)}
                >
                  Acknowledge
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="hint">No pending deliveries loaded.</p>
        )}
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
