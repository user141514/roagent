import { FormEvent, useEffect, useMemo, useState } from "react";

import { BilingualLabel } from "./components/bilingual-label";
import { MissionShell, type WorkspaceKey } from "./components/mission-shell";
import { createRuntimeClient } from "./runtime-client/client";
import type { components } from "./runtime-client/schema";
import { bilingualAria, taskCopy, taskStateCopy } from "./ui-copy";

type AgentView = components["schemas"]["AgentView"];
type GoalView = components["schemas"]["GoalView"];
type ArtifactView = components["schemas"]["ArtifactView"];
type TaskView = components["schemas"]["TaskView"];
type EventView = components["schemas"]["EventView"];
type CommandReceiptView = components["schemas"]["CommandReceiptView"];
type ResourceBindingView = components["schemas"]["ResourceBindingView"];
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

function taskOwnsActiveWorktree(state: string): boolean {
  return state === "pending" || state === "running" || state === "cancelling";
}

export function App() {
  const client = useMemo(() => createRuntimeClient(window.location.origin), []);
  const [health, setHealth] = useState<unknown>({ status: "loading" });
  const [activeView, setActiveView] = useState<WorkspaceKey>("overview");
  const [agents, setAgents] = useState<AgentView[]>([]);
  const [goals, setGoals] = useState<GoalView[]>([]);
  const [tasks, setTasks] = useState<TaskView[]>([]);
  const [artifacts, setArtifacts] = useState<ArtifactView[]>([]);
  const [topics, setTopics] = useState<TopicView[]>([]);
  const [inventoryError, setInventoryError] = useState("");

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
  const [taskWorktree, setTaskWorktree] = useState<ResourceBindingView | null>(null);
  const [taskError, setTaskError] = useState("");
  const [taskActionMessage, setTaskActionMessage] = useState("");
  const [reconcileReason, setReconcileReason] = useState("");
  const [reconcileConfirmed, setReconcileConfirmed] = useState(false);
  const [provisionGoalId, setProvisionGoalId] = useState("");
  const [provisionTitle, setProvisionTitle] = useState("");
  const [provisionWorktree, setProvisionWorktree] = useState("");
  const [provisionAgentId, setProvisionAgentId] = useState("");
  const [isProvisioning, setIsProvisioning] = useState(false);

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

  useEffect(() => {
    void refreshInventories();
  }, [client]);

  async function refreshInventories() {
    setInventoryError("");
    const [agentsResponse, goalsResponse, tasksResponse, artifactsResponse, topicsResponse] =
      await Promise.all([
        client.GET("/agents"),
        client.GET("/goals"),
        client.GET("/tasks"),
        client.GET("/artifacts"),
        client.GET("/topics"),
      ]);

    const error =
      agentsResponse.error ??
      goalsResponse.error ??
      tasksResponse.error ??
      artifactsResponse.error ??
      topicsResponse.error;

    if (error) {
      setInventoryError(errorText(error));
      return;
    }

    setAgents(agentsResponse.data ?? []);
    setGoals(goalsResponse.data ?? []);
    setTasks(tasksResponse.data ?? []);
    setArtifacts(artifactsResponse.data ?? []);
    setTopics(topicsResponse.data ?? []);
  }

  function agentName(agentId: string) {
    return agents.find((item) => item.agent_id === agentId)?.name ?? agentId;
  }

  async function loadTaskWorktree(id: string) {
    const { data, error } = await client.GET("/tasks/{task_id}/worktree", {
      params: { path: { task_id: id } },
    });
    if (error) {
      setTaskWorktree(null);
      return null;
    }
    setTaskWorktree(data ?? null);
    return data ?? null;
  }

  async function loadGoal(id: string) {
    setGoalError("");
    setGoalId(id);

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
      await Promise.all([loadGoal(createdId), refreshInventories()]);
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

  async function loadTask(id: string) {
    setTaskError("");
    setTask(null);
    setTaskWorktree(null);
    setTaskId(id);

    const { data, error } = await client.GET("/tasks/{task_id}", {
      params: { path: { task_id: id } },
    });
    if (error) {
      setTaskError(errorText(error));
      return;
    }
    const loadedTask = data ?? null;
    setTask(loadedTask);
    if (loadedTask && taskOwnsActiveWorktree(loadedTask.state)) {
      await loadTaskWorktree(id);
    } else {
      setTaskWorktree(null);
    }
    setReconcileReason("");
    setReconcileConfirmed(false);
  }

  async function lookupTask(event: FormEvent) {
    event.preventDefault();
    const id = taskId.trim();
    if (!id) {
      setTaskError("Enter a task id.");
      return;
    }
    await loadTask(id);
  }

  async function provisionTask(event: FormEvent) {
    event.preventDefault();
    setTaskError("");
    setTaskActionMessage("");

    const goalId = provisionGoalId.trim();
    const title = provisionTitle.trim();
    const worktreeLocator = provisionWorktree.trim();
    const selectedAgentId = provisionAgentId.trim();

    if (!goalId || !title || !worktreeLocator) {
      setTaskError("Goal, Task instruction and local workspace are required.");
      return;
    }

    setIsProvisioning(true);
    const { data, error } = await client.POST("/tasks/provision", {
      body: {
        goal_id: goalId,
        title,
        worktree_locator: worktreeLocator,
        agent_id: selectedAgentId || null,
      },
    });
    setIsProvisioning(false);

    if (error) {
      setTaskError(errorText(error));
      return;
    }

    const createdTaskId = data?.result.task_id;
    if (typeof createdTaskId !== "string") {
      setTaskError("Provisioning succeeded without a durable task_id.");
      return;
    }

    setTaskActionMessage(
      taskCopy.provisioned.zh + " · " + taskCopy.provisioned.en,
    );
    setProvisionTitle("");
    await refreshInventories();
    await loadTask(createdTaskId);
  }

  async function abandonTask() {
    if (!task) {
      return;
    }
    setTaskError("");
    setTaskActionMessage("");

    const { data, error } = await client.POST("/tasks/{task_id}/abandon", {
      params: { path: { task_id: task.task_id } },
      body: {},
    });
    if (error) {
      setTaskError(errorText(error));
      return;
    }

    setTask(data ?? null);
    setTaskWorktree(null);
    setTaskActionMessage(
      taskCopy.abandoned.zh + " · " + taskCopy.abandoned.en,
    );
    await refreshInventories();
  }

  async function runTask() {
    if (!task) {
      return;
    }
    setTaskError("");
    setTaskActionMessage(
      taskCopy.runningRequest.zh + " · " + taskCopy.runningRequest.en,
    );

    const { data, error } = await client.POST("/tasks/{task_id}/run", {
      params: { path: { task_id: task.task_id } },
    });
    if (error) {
      setTaskError(errorText(error));
      setTaskActionMessage("");
      await Promise.all([loadTask(task.task_id), refreshInventories()]);
      return;
    }
    const completedTask = data ?? null;
    setTask(completedTask);
    if (completedTask && taskOwnsActiveWorktree(completedTask.state)) {
      await loadTaskWorktree(task.task_id);
    } else {
      setTaskWorktree(null);
    }
    setTaskActionMessage(
      taskCopy.runCompleted.zh + " · " + taskCopy.runCompleted.en,
    );
    await refreshInventories();
  }

  async function cancelTask() {
    if (!task) {
      return;
    }
    setTaskError("");
    setTaskActionMessage(
      taskCopy.cancelRequested.zh + " · " + taskCopy.cancelRequested.en,
    );

    const { data, error } = await client.POST("/tasks/{task_id}/cancel", {
      params: { path: { task_id: task.task_id } },
    });
    if (error) {
      setTaskError(errorText(error));
      setTaskActionMessage("");
      return;
    }
    const cancelledTask = data ?? null;
    setTask(cancelledTask);
    if (cancelledTask && taskOwnsActiveWorktree(cancelledTask.state)) {
      await loadTaskWorktree(task.task_id);
    } else {
      setTaskWorktree(null);
    }
    setTaskActionMessage(
      taskCopy.cancelCompleted.zh + " · " + taskCopy.cancelCompleted.en,
    );
    await refreshInventories();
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
    setTaskWorktree(null);
    setReconcileReason("");
    setReconcileConfirmed(false);
    setTaskActionMessage("Reconciliation completed and authoritative task state refreshed.");
    await refreshInventories();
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
      await Promise.all([loadTaskArtifacts(taskId), refreshInventories()]);
    }
  }

  async function loadArtifact(id: string) {
    setArtifactError("");
    setArtifactId(id);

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

  async function inspectArtifact(event: FormEvent) {
    event.preventDefault();

    const id = artifactId.trim();
    if (!id) {
      setArtifactError("Enter an artifact id.");
      return;
    }

    await loadArtifact(id);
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
    setTopicId(id);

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
      await Promise.all([loadTopic(createdId), refreshInventories()]);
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

  const healthReady =
    !!health &&
    typeof health === "object" &&
    "ready" in health &&
    (health as { ready?: unknown }).ready === true;

  const activeAgents = agents.filter((item) => item.state === "active");
  const provisionNeedsAgentSelection = activeAgents.length > 1;
  const provisionBlockedNoActive = agents.length > 0 && activeAgents.length === 0;
  const provisionReady =
    !!provisionGoalId.trim() &&
    !!provisionTitle.trim() &&
    !!provisionWorktree.trim() &&
    !provisionBlockedNoActive &&
    (!provisionNeedsAgentSelection || !!provisionAgentId.trim()) &&
    !isProvisioning;

  const inspectorValue: unknown =
    activeView === "overview"
      ? health
      : activeView === "goals"
        ? goal ?? goalMutation
        : activeView === "tasks"
          ? task
            ? { task, worktree: taskWorktree }
            : null
          : activeView === "artifacts"
            ? artifact ?? artifactMutation ?? taskArtifacts
            : activeView === "channels"
              ? topic ?? topicMutation ?? {
                  deadline,
                  retained,
                  subscriptions,
                  pendingDeliveries,
                }
              : events;

  const inspectorHint =
    activeView === "overview"
      ? "Runtime health is transport state, not a second lifecycle authority."
      : activeView === "goals"
        ? "Goal identity and Task membership are read from Runtime Core."
        : activeView === "tasks"
          ? "Task lifecycle, incarnation and evidence remain Runtime Core authority."
          : activeView === "artifacts"
            ? "Artifact rows are durable references, not file existence or completion proof."
            : activeView === "channels"
              ? "Delivery and retention state are Runtime Core projections."
              : "Event payloads explain accepted runtime transitions.";

  return (
    <MissionShell
      activeView={activeView}
      health={health}
      inspector={
        <>
          <div className="inspector-section">
            <div className="inspector-section-title">
              <span>Current projection</span>
              <code>{activeView}</code>
            </div>
            {inspectorValue ? (
              <JsonBlock value={inspectorValue} />
            ) : (
              <div className="inspector-empty">
                <strong>No projection selected</strong>
                <span>Choose or load an object in the workspace.</span>
              </div>
            )}
          </div>
          <div className="inspector-footnote">{inspectorHint}</div>
        </>
      }
      onViewChange={setActiveView}
    >
      {inventoryError ? <div className="error-banner">{inventoryError}</div> : null}
      {activeView === "overview" ? (
        <div className="workspace-stack">
          <div className="workspace-hero">
            <p className="workspace-kicker">Local-first agent operations</p>
            <h2>Operate the work, not the machinery.</h2>
            <p>
              Goals, Tasks, Channels and Artifacts stay simple here. Runtime
              ownership, receipts, incarnations and evidence remain available
              in the inspector when you need to diagnose them.
            </p>
          </div>

          <div className="overview-grid">
            <button
              className="overview-card"
              onClick={() => setActiveView("goals")}
              type="button"
            >
              <span className="overview-card-index">01</span>
              <strong>Goals</strong>
              <p>Define intent and acceptance criteria.</p>
              <span className="overview-card-link">Open goals →</span>
            </button>
            <button
              className="overview-card"
              onClick={() => setActiveView("tasks")}
              type="button"
            >
              <span className="overview-card-index">02</span>
              <strong>Tasks</strong>
              <p>Inspect execution, run, cancel and recover.</p>
              <span className="overview-card-link">Open tasks →</span>
            </button>
            <button
              className="overview-card"
              onClick={() => setActiveView("channels")}
              type="button"
            >
              <span className="overview-card-index">03</span>
              <strong>Channels</strong>
              <p>Understand what information flows and where.</p>
              <span className="overview-card-link">Open channels →</span>
            </button>
            <button
              className="overview-card"
              onClick={() => setActiveView("artifacts")}
              type="button"
            >
              <span className="overview-card-index">04</span>
              <strong>Artifacts</strong>
              <p>Track durable output references from Tasks.</p>
              <span className="overview-card-link">Open artifacts →</span>
            </button>
          </div>

          <div className="workspace-grid two-up">
            <article className="surface-card">
              <div className="surface-card-header">
                <div>
                  <span className="surface-eyebrow">Runtime</span>
                  <h3>Local daemon</h3>
                </div>
                <span className={healthReady ? "status-pill success" : "status-pill neutral"}>
                  {healthReady ? "Ready" : "Checking"}
                </span>
              </div>
              <div className="metric-row">
                <span>Authority</span>
                <strong>Runtime Core</strong>
              </div>
              <div className="metric-row">
                <span>Schema</span>
                <strong>
                  {health && typeof health === "object" && "schema_version" in health
                    ? String((health as { schema_version?: unknown }).schema_version ?? "—")
                    : "—"}
                </strong>
              </div>
            </article>

            <article className="surface-card principle-card">
              <span className="surface-eyebrow">Operating principle</span>
              <blockquote>
                User manages goals. Runtime manages agents. Protocol detail is
                drill-down, not onboarding.
              </blockquote>
              <p>
                The center workspace shows the product model; the right inspector
                keeps the rigorous runtime visible without making it the product.
              </p>
            </article>
          </div>
        </div>
      ) : null}

      {activeView === "goals" ? (
        <div className="workspace-stack">
          <div className="workspace-heading">
            <div>
              <p className="workspace-kicker">Intent</p>
              <h2>Goals</h2>
              <p>Describe what should happen and how success will be recognized.</p>
            </div>
          </div>

          <div className="workspace-grid two-up">
            <article className="surface-card">
              <div className="surface-card-header">
                <div>
                  <span className="surface-eyebrow">New Goal</span>
                  <h3>Create intent</h3>
                </div>
              </div>
              <form className="stacked-form" onSubmit={createGoal}>
                <label>
                  <span>Goal title</span>
                  <input
                    aria-label="Goal title"
                    value={goalTitle}
                    onChange={(event) => setGoalTitle(event.target.value)}
                    placeholder="What should happen?"
                  />
                </label>
                <label>
                  <span>Acceptance criteria</span>
                  <input
                    aria-label="Goal acceptance criteria"
                    value={goalAcceptanceCriteria}
                    onChange={(event) => setGoalAcceptanceCriteria(event.target.value)}
                    placeholder="How will success be recognized?"
                  />
                </label>
                <button type="submit">Create Goal</button>
              </form>
            </article>

            <article className="surface-card">
              <div className="surface-card-header">
                <div>
                  <span className="surface-eyebrow">Browse</span>
                  <h3>Existing Goals</h3>
                </div>
                <span className="count-badge">{goals.length}</span>
              </div>
              {goals.length ? (
                <div className="inventory-list">
                  {goals.map((item) => (
                    <button
                      className={
                        goal?.goal_id === item.goal_id
                          ? "inventory-row selected"
                          : "inventory-row"
                      }
                      key={item.goal_id}
                      onClick={() => void loadGoal(item.goal_id)}
                      type="button"
                    >
                      <span className="inventory-row-main">
                        <strong>{item.title}</strong>
                        <small>{item.acceptance_criteria}</small>
                      </span>
                      <span className="inventory-arrow">→</span>
                    </button>
                  ))}
                </div>
              ) : (
                <p className="surface-help">No Goals have been created yet.</p>
              )}
              <details className="advanced-lookup">
                <summary>Advanced: open by Goal id</summary>
                <form className="inline-form" onSubmit={inspectGoal}>
                  <input
                    aria-label="Goal id"
                    value={goalId}
                    onChange={(event) => setGoalId(event.target.value)}
                    placeholder="goal_..."
                  />
                  <button type="submit">Open</button>
                </form>
              </details>
            </article>
          </div>

          {goalError ? <div className="error-banner">{goalError}</div> : null}

          {goal ? (
            <article className="entity-sheet">
              <div className="entity-sheet-header">
                <div>
                  <span className="surface-eyebrow">Selected Goal</span>
                  <h3>{goal.title}</h3>
                  <p>{goal.acceptance_criteria}</p>
                </div>
                <code className="entity-id">{goal.goal_id}</code>
              </div>

              <div className="entity-section">
                <div className="section-heading">
                  <div>
                    <span className="surface-eyebrow">Execution</span>
                    <h4>Bound Tasks</h4>
                  </div>
                  <span className="count-badge">{goalTasks.length}</span>
                </div>
                {goalTasks.length ? (
                  <ul className="entity-list">
                    {goalTasks.map((item) => (
                      <li key={item.task_id}>
                        <div>
                          <strong>{item.title}</strong>
                          <code>{item.task_id}</code>
                        </div>
                        <span className={`status-pill state-${item.state}`}>
                          {item.state}
                        </span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <div className="empty-state compact">
                    <strong>No Tasks yet</strong>
                    <span>This Goal has intent but no bound execution units.</span>
                  </div>
                )}
              </div>
            </article>
          ) : (
            <div className="empty-state">
              <span className="empty-state-mark">G</span>
              <strong>No Goal selected</strong>
              <p>Create a Goal or open one by id to see its intent and Tasks.</p>
            </div>
          )}
        </div>
      ) : null}

      {activeView === "tasks" ? (
        <div className="workspace-stack">
          <div className="workspace-heading">
            <div>
              <p className="workspace-kicker">
                <BilingualLabel copy={taskCopy.provisionKicker} compact />
              </p>
              <h2>
                <BilingualLabel copy={taskCopy.heading} />
              </h2>
              <p>
                {taskCopy.headingDescription.zh}
                <span className="copy-en-line">{taskCopy.headingDescription.en}</span>
              </p>
            </div>
          </div>

          <article className="task-provision-card">
            <div className="task-provision-art" aria-hidden="true">
              <span className="task-provision-index">01</span>
              <div className="task-provision-orbit">
                <span className="orbit-core">R</span>
                <span className="orbit-node node-goal">G</span>
                <span className="orbit-node node-task">T</span>
                <span className="orbit-node node-worktree">W</span>
              </div>
              <div className="task-provision-art-copy">
                <span>GOAL</span>
                <i>→</i>
                <span>TASK</span>
                <i>→</i>
                <span>WORKTREE</span>
              </div>
            </div>

            <div className="task-provision-body">
              <div className="task-provision-heading">
                <div>
                  <span className="surface-eyebrow">
                    <BilingualLabel copy={taskCopy.provisionKicker} compact />
                  </span>
                  <h3>
                    <BilingualLabel copy={taskCopy.provisionTitle} />
                  </h3>
                  <p>
                    {taskCopy.provisionDescription.zh}
                    <span className="copy-en-line">
                      {taskCopy.provisionDescription.en}
                    </span>
                  </p>
                </div>
                <span className="runtime-owned-chip">
                  Runtime Core
                  <small>owns provisioning</small>
                </span>
              </div>

              <form className="task-provision-form" onSubmit={provisionTask}>
                <label>
                  <span>
                    <BilingualLabel copy={taskCopy.goal} compact />
                  </span>
                  <select
                    aria-label={bilingualAria(taskCopy.goal)}
                    value={provisionGoalId}
                    onChange={(event) => setProvisionGoalId(event.target.value)}
                  >
                    <option value="">
                      {goals.length
                        ? "选择目标 / Select a Goal…"
                        : "请先创建目标 / Create a Goal first"}
                    </option>
                    {goals.map((item) => (
                      <option key={item.goal_id} value={item.goal_id}>
                        {item.title}
                      </option>
                    ))}
                  </select>
                </label>

                <label>
                  <span>
                    <BilingualLabel copy={taskCopy.instruction} compact />
                  </span>
                  <input
                    aria-label={bilingualAria(taskCopy.instruction)}
                    value={provisionTitle}
                    onChange={(event) => setProvisionTitle(event.target.value)}
                    placeholder="例如：完成这次边界明确的实现 / e.g. implement the bounded change"
                  />
                </label>

                <label>
                  <span>
                    <BilingualLabel copy={taskCopy.workspace} compact />
                  </span>
                  <input
                    aria-label={bilingualAria(taskCopy.workspace)}
                    value={provisionWorktree}
                    onChange={(event) => setProvisionWorktree(event.target.value)}
                    placeholder="E:/repo/worktree"
                  />
                </label>

                <div className="runtime-assignment">
                  <span className="runtime-assignment-dot" />
                  <div>
                    <strong>
                      <BilingualLabel copy={taskCopy.runtimeAssignedAgent} />
                    </strong>
                    <span>
                      {agents.length === 0
                        ? taskCopy.defaultAgent.zh + " · " + taskCopy.defaultAgent.en
                        : activeAgents.length === 1
                          ? agentName(activeAgents[0].agent_id) + " · ACTIVE"
                          : provisionBlockedNoActive
                            ? taskCopy.noActiveAgent.zh + " · " + taskCopy.noActiveAgent.en
                            : taskCopy.agentAmbiguous.zh + " · " + taskCopy.agentAmbiguous.en}
                    </span>
                  </div>
                </div>

                {provisionNeedsAgentSelection ? (
                  <details className="provision-advanced" open={!provisionAgentId}>
                    <summary>
                      <BilingualLabel copy={taskCopy.advancedAgent} compact />
                    </summary>
                    <label>
                      <span>
                        <BilingualLabel copy={taskCopy.agent} compact />
                      </span>
                      <select
                        aria-label={bilingualAria(taskCopy.advancedAgent)}
                        value={provisionAgentId}
                        onChange={(event) => setProvisionAgentId(event.target.value)}
                      >
                        <option value="">选择活动 Agent / Select active Agent…</option>
                        {activeAgents.map((item) => (
                          <option key={item.agent_id} value={item.agent_id}>
                            {item.name} · {item.agent_id}
                          </option>
                        ))}
                      </select>
                    </label>
                  </details>
                ) : null}

                {provisionBlockedNoActive ? (
                  <div className="provision-warning">
                    {taskCopy.noActiveAgent.zh}
                    <span>{taskCopy.noActiveAgent.en}</span>
                  </div>
                ) : null}

                <button
                  className="provision-primary-action"
                  type="submit"
                  disabled={!provisionReady}
                >
                  <BilingualLabel
                    copy={isProvisioning ? taskCopy.provisioning : taskCopy.provision}
                  />
                  <span aria-hidden="true">→</span>
                </button>
              </form>
            </div>
          </article>

          <article className="surface-card">
            <div className="surface-card-header">
              <div>
                <span className="surface-eyebrow">
                  <BilingualLabel copy={taskCopy.browseKicker} compact />
                </span>
                <h3>
                  <BilingualLabel copy={taskCopy.runtimeTasks} />
                </h3>
              </div>
              <span className="count-badge">{tasks.length}</span>
            </div>
            {tasks.length ? (
              <div className="inventory-list">
                {tasks.map((item) => (
                  <button
                    className={
                      task?.task_id === item.task_id
                        ? "inventory-row selected"
                        : "inventory-row"
                    }
                    key={item.task_id}
                    onClick={() => void loadTask(item.task_id)}
                    type="button"
                  >
                    <span className="inventory-row-main">
                      <strong>{item.title}</strong>
                      <small>
                        {agentName(item.agent_id)}
                        {item.goal_id ? " · Goal-bound" : " · Unbound"}
                      </small>
                    </span>
                    <span className={`status-pill state-${item.state}`}>
                      <BilingualLabel
                        compact
                        copy={
                          taskStateCopy[item.state] ?? {
                            zh: item.state,
                            en: item.state,
                          }
                        }
                      />
                    </span>
                  </button>
                ))}
              </div>
            ) : (
              <p className="surface-help">
                {taskCopy.noTasks.zh} · {taskCopy.noTasks.en}
              </p>
            )}
            <details className="advanced-lookup">
              <summary>
                <BilingualLabel copy={taskCopy.advancedLookup} compact />
              </summary>
              <form className="inline-form" onSubmit={lookupTask}>
                <input
                  aria-label="Task id"
                  value={taskId}
                  onChange={(event) => setTaskId(event.target.value)}
                  placeholder="task_..."
                />
                <button type="submit">
                  <BilingualLabel copy={taskCopy.open} compact />
                </button>
              </form>
            </details>
          </article>

          {taskError ? <div className="error-banner">{taskError}</div> : null}
          {taskActionMessage ? (
            <div className="info-banner">{taskActionMessage}</div>
          ) : null}

          {task ? (
            <article className="entity-sheet task-sheet">
              <div className="entity-sheet-header">
                <div>
                  <span className="surface-eyebrow">
                    <BilingualLabel copy={taskCopy.selectedTask} compact />
                  </span>
                  <h3>{task.title}</h3>
                  <div className="entity-meta">
                    <code>{task.task_id}</code>
                    {task.goal_id ? (
                      <span>
                        目标 / Goal ·{" "}
                        {goals.find((item) => item.goal_id === task.goal_id)?.title ??
                          task.goal_id}
                      </span>
                    ) : (
                      <span>未绑定目标 / Unbound Goal</span>
                    )}
                  </div>
                </div>
                <span className={`status-pill large state-${task.state}`}>
                  <BilingualLabel
                    compact
                    copy={
                      taskStateCopy[task.state] ?? {
                        zh: task.state,
                        en: task.state,
                      }
                    }
                  />
                </span>
              </div>

              {task.state === "pending" ? (
                <div className="task-action-row">
                  <button type="button" onClick={() => void runTask()}>
                    <BilingualLabel copy={taskCopy.run} />
                  </button>
                  <button
                    className="button-secondary"
                    type="button"
                    onClick={() => void abandonTask()}
                  >
                    <BilingualLabel copy={taskCopy.abandon} />
                  </button>
                </div>
              ) : task.state === "running" ? (
                <div className="task-action-row">
                  <button
                    className="button-secondary"
                    type="button"
                    onClick={() => void cancelTask()}
                  >
                    <BilingualLabel copy={taskCopy.cancel} />
                  </button>
                </div>
              ) : null}

              {(task.state === "running" || task.state === "cancelling") &&
              task.incarnation_id ? (
                <form className="recovery-card" onSubmit={reconcileTask}>
                  <div>
                    <span className="surface-eyebrow">
                      <BilingualLabel copy={taskCopy.recoveryBoundary} compact />
                    </span>
                    <h4>
                      <BilingualLabel copy={taskCopy.recoveryTitle} />
                    </h4>
                    <p>
                      {taskCopy.recoveryDescription.zh}
                      <span className="copy-en-line">
                        {taskCopy.recoveryDescription.en}
                      </span>
                    </p>
                  </div>
                  <label>
                    <span>
                      <BilingualLabel copy={taskCopy.recoveryEvidence} compact />
                    </span>
                    <input
                      aria-label="Reconciliation reason"
                      value={reconcileReason}
                      onChange={(event) => setReconcileReason(event.target.value)}
                      placeholder="Why is the external effect known to be stopped?"
                    />
                  </label>
                  <label className="check-row">
                    <input
                      type="checkbox"
                      checked={reconcileConfirmed}
                      onChange={(event) => setReconcileConfirmed(event.target.checked)}
                    />
                    <span>
                      {taskCopy.confirmQuiescent.zh}
                      <span className="copy-en-line">
                        {taskCopy.confirmQuiescent.en}
                      </span>
                    </span>
                  </label>
                  <button
                    className="button-danger"
                    type="submit"
                    disabled={!reconcileConfirmed || !reconcileReason.trim()}
                  >
                    <BilingualLabel copy={taskCopy.recover} />
                  </button>
                </form>
              ) : null}

              <div className="task-worktree-binding">
                <div>
                  <span className="surface-eyebrow">
                    <BilingualLabel copy={taskCopy.worktree} compact />
                  </span>
                  <strong>
                    {taskWorktree?.locator ??
                      (taskCopy.noWorktree.zh + " · " + taskCopy.noWorktree.en)}
                  </strong>
                </div>
                {taskWorktree ? (
                  <div className="binding-identities">
                    <code>{taskWorktree.resource_id}</code>
                    <code>{taskWorktree.claim_id}</code>
                  </div>
                ) : null}
              </div>

              <div className="workspace-grid three-up task-facts">
                <div className="fact-card">
                  <span>
                    <BilingualLabel copy={taskCopy.agent} compact />
                  </span>
                  <strong>{agentName(task.agent_id)}</strong>
                  <code>{task.agent_id}</code>
                </div>
                <div className="fact-card">
                  <span>
                    <BilingualLabel copy={taskCopy.incarnation} compact />
                  </span>
                  <code>{task.incarnation_id ?? "未开始 / not running"}</code>
                </div>
                <div className="fact-card">
                  <span>
                    <BilingualLabel copy={taskCopy.evidence} compact />
                  </span>
                  <code>{task.evidence_observation_id ?? "无 / none"}</code>
                </div>
              </div>
            </article>
          ) : (
            <div className="empty-state">
              <span className="empty-state-mark">T</span>
              <strong>
                {taskCopy.noTaskSelected.zh} · {taskCopy.noTaskSelected.en}
              </strong>
              <p>从上方列表选择任务，查看执行、工作区绑定与恢复控制。</p>
              <span>Select a Task above to inspect execution, binding and recovery.</span>
            </div>
          )}
        </div>
      ) : null}

      {activeView === "artifacts" ? (
        <div className="workspace-stack">
          <div className="workspace-heading">
            <div>
              <p className="workspace-kicker">Durable outputs</p>
              <h2>Artifacts</h2>
              <p>
                Register output references without turning the browser into a file
                store or a completion authority.
              </p>
            </div>
          </div>

          <div className="workspace-grid two-up">
            <article className="surface-card">
              <div className="surface-card-header">
                <div>
                  <span className="surface-eyebrow">Register</span>
                  <h3>New Artifact reference</h3>
                </div>
              </div>
              <form className="stacked-form" onSubmit={createArtifact}>
                <label>
                  <span>Owning Task</span>
                  <select
                    aria-label="Artifact task id"
                    value={artifactTaskId}
                    onChange={(event) => setArtifactTaskId(event.target.value)}
                  >
                    <option value="">Select a Task…</option>
                    {tasks.map((item) => (
                      <option key={item.task_id} value={item.task_id}>
                        {item.title} · {item.state}
                      </option>
                    ))}
                  </select>
                </label>
                <div className="form-row">
                  <label>
                    <span>Name</span>
                    <input
                      aria-label="Artifact name"
                      value={artifactName}
                      onChange={(event) => setArtifactName(event.target.value)}
                      placeholder="report.md"
                    />
                  </label>
                  <label>
                    <span>Kind</span>
                    <input
                      aria-label="Artifact kind"
                      value={artifactKind}
                      onChange={(event) => setArtifactKind(event.target.value)}
                      placeholder="file"
                    />
                  </label>
                </div>
                <label>
                  <span>Locator</span>
                  <input
                    aria-label="Artifact locator"
                    value={artifactLocator}
                    onChange={(event) => setArtifactLocator(event.target.value)}
                    placeholder="E:/worktree/report.md"
                  />
                </label>
                <button type="submit">Register Artifact</button>
              </form>
            </article>

            <article className="surface-card">
              <div className="surface-card-header">
                <div>
                  <span className="surface-eyebrow">Browse</span>
                  <h3>Artifact references</h3>
                </div>
                <span className="count-badge">{artifacts.length}</span>
              </div>
              {artifacts.length ? (
                <div className="inventory-list">
                  {artifacts.map((item) => (
                    <button
                      className={
                        artifact?.artifact_id === item.artifact_id
                          ? "inventory-row selected"
                          : "inventory-row"
                      }
                      key={item.artifact_id}
                      onClick={() => void loadArtifact(item.artifact_id)}
                      type="button"
                    >
                      <span className="inventory-row-main">
                        <strong>{item.name}</strong>
                        <small>{item.locator}</small>
                      </span>
                      <span className="status-pill neutral">{item.kind}</span>
                    </button>
                  ))}
                </div>
              ) : (
                <p className="surface-help">No Artifact references exist yet.</p>
              )}
              <form className="stacked-form separated-form" onSubmit={inspectTaskArtifacts}>
                <label>
                  <span>Show outputs from Task</span>
                  <select
                    aria-label="Artifact task lookup"
                    value={artifactTaskId}
                    onChange={(event) => setArtifactTaskId(event.target.value)}
                  >
                    <option value="">Select a Task…</option>
                    {tasks.map((item) => (
                      <option key={item.task_id} value={item.task_id}>
                        {item.title} · {item.state}
                      </option>
                    ))}
                  </select>
                </label>
                <button className="button-secondary" type="submit">
                  Load Task Artifacts
                </button>
              </form>
              <details className="advanced-lookup">
                <summary>Advanced: open by Artifact id</summary>
                <form className="inline-form" onSubmit={inspectArtifact}>
                  <input
                    aria-label="Artifact id"
                    value={artifactId}
                    onChange={(event) => setArtifactId(event.target.value)}
                    placeholder="artifact_..."
                  />
                  <button type="submit">Open</button>
                </form>
              </details>
            </article>
          </div>

          {artifactError ? <div className="error-banner">{artifactError}</div> : null}

          {artifact ? (
            <article className="entity-sheet">
              <div className="entity-sheet-header">
                <div>
                  <span className="surface-eyebrow">{artifact.kind}</span>
                  <h3>{artifact.name}</h3>
                  <p className="artifact-locator">{artifact.locator}</p>
                </div>
                <code className="entity-id">{artifact.artifact_id}</code>
              </div>
              <div className="metric-row">
                <span>Owning Task</span>
                <code>{artifact.task_id}</code>
              </div>
            </article>
          ) : null}

          <article className="surface-card">
            <div className="section-heading">
              <div>
                <span className="surface-eyebrow">Task projection</span>
                <h3>Artifact references</h3>
              </div>
              <span className="count-badge">{taskArtifacts.length}</span>
            </div>
            {taskArtifacts.length ? (
              <ul className="entity-list">
                {taskArtifacts.map((item) => (
                  <li key={item.artifact_id}>
                    <div>
                      <strong>{item.name}</strong>
                      <code>{item.locator}</code>
                    </div>
                    <span className="status-pill neutral">{item.kind}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <div className="empty-state compact">
                <strong>No Artifact references loaded</strong>
                <span>Load a Task projection to inspect durable outputs.</span>
              </div>
            )}
          </article>
        </div>
      ) : null}

      {activeView === "channels" ? (
        <div className="workspace-stack">
          <div className="workspace-heading">
            <div>
              <p className="workspace-kicker">Messaging</p>
              <h2>Channels</h2>
              <p>Topics make information flow inspectable without becoming lifecycle truth.</p>
            </div>
          </div>

          <div className="workspace-grid two-up">
            <article className="surface-card">
              <div className="surface-card-header">
                <div>
                  <span className="surface-eyebrow">Topic</span>
                  <h3>Create Channel</h3>
                </div>
              </div>
              <form className="stacked-form" onSubmit={createTopic}>
                <label>
                  <span>Name</span>
                  <input
                    aria-label="Topic name"
                    value={topicName}
                    onChange={(event) => setTopicName(event.target.value)}
                    placeholder="review.verdict"
                  />
                </label>
                <label>
                  <span>Payload schema</span>
                  <input
                    aria-label="Payload schema"
                    value={payloadSchema}
                    onChange={(event) => setPayloadSchema(event.target.value)}
                    placeholder="review.verdict/v1"
                  />
                </label>
                <div className="form-row">
                  <label>
                    <span>Reliability</span>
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
                  </label>
                  <label>
                    <span>Durability</span>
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
                  </label>
                </div>
                <div className="form-row">
                  <label>
                    <span>History</span>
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
                  </label>
                  <label>
                    <span>Depth</span>
                    <input
                      aria-label="History depth"
                      inputMode="numeric"
                      value={depth}
                      onChange={(event) => setDepth(event.target.value)}
                      placeholder="10"
                    />
                  </label>
                </div>
                <button type="submit">Create Channel</button>
              </form>
            </article>

            <article className="surface-card">
              <div className="surface-card-header">
                <div>
                  <span className="surface-eyebrow">Browse</span>
                  <h3>Existing Channels</h3>
                </div>
                <span className="count-badge">{topics.length}</span>
              </div>
              {topics.length ? (
                <div className="inventory-list">
                  {topics.map((item) => (
                    <button
                      className={
                        topic?.topic_id === item.topic_id
                          ? "inventory-row selected"
                          : "inventory-row"
                      }
                      key={item.topic_id}
                      onClick={() => void loadTopic(item.topic_id)}
                      type="button"
                    >
                      <span className="inventory-row-main">
                        <strong>{item.name}</strong>
                        <small>{item.payload_schema}</small>
                      </span>
                      <span className="status-pill neutral">
                        {item.policy.reliability}
                      </span>
                    </button>
                  ))}
                </div>
              ) : (
                <p className="surface-help">No Channels exist yet.</p>
              )}

              <details className="advanced-lookup">
                <summary>Advanced: open by Topic id</summary>
                <form className="inline-form" onSubmit={inspectTopic}>
                  <input
                    aria-label="Topic id"
                    value={topicId}
                    onChange={(event) => setTopicId(event.target.value)}
                    placeholder="topic_..."
                  />
                  <button type="submit">Open</button>
                </form>
              </details>

              <div className="split-actions">
                <form className="stacked-form" onSubmit={subscribeTopic}>
                  <label>
                    <span>Subscriber Agent</span>
                    <select
                      aria-label="Subscriber agent id"
                      value={subscriberAgentId}
                      onChange={(event) => setSubscriberAgentId(event.target.value)}
                    >
                      <option value="">Select an Agent…</option>
                      {agents.map((item) => (
                        <option key={item.agent_id} value={item.agent_id}>
                          {item.name} · {item.state}
                        </option>
                      ))}
                    </select>
                  </label>
                  <button className="button-secondary" type="submit">
                    Subscribe
                  </button>
                </form>
                <form className="stacked-form" onSubmit={publishTopic}>
                  <label>
                    <span>Publish payload</span>
                    <input
                      aria-label="Publish JSON"
                      value={publishPayload}
                      onChange={(event) => setPublishPayload(event.target.value)}
                      placeholder='{"value":1}'
                    />
                  </label>
                  <button type="submit">Publish</button>
                </form>
              </div>
            </article>
          </div>

          {topicError ? <div className="error-banner">{topicError}</div> : null}

          {topic ? (
            <article className="entity-sheet">
              <div className="entity-sheet-header">
                <div>
                  <span className="surface-eyebrow">Selected Channel</span>
                  <h3>{topic.name}</h3>
                  <code>{topic.topic_id}</code>
                </div>
                <span className="status-pill neutral">{topic.policy.reliability}</span>
              </div>
              <div className="workspace-grid three-up">
                <div className="fact-card">
                  <span>Durability</span>
                  <strong>{topic.policy.durability}</strong>
                </div>
                <div className="fact-card">
                  <span>History</span>
                  <strong>{topic.policy.history}</strong>
                </div>
                <div className="fact-card">
                  <span>Deadline</span>
                  <strong>{deadline?.missed ? "missed" : "healthy"}</strong>
                </div>
              </div>

              <div className="workspace-grid two-up entity-section">
                <div>
                  <div className="section-heading">
                    <div>
                      <span className="surface-eyebrow">Routing</span>
                      <h4>Subscriptions</h4>
                    </div>
                    <span className="count-badge">{subscriptions.length}</span>
                  </div>
                  {subscriptions.length ? (
                    <ul className="entity-list">
                      {subscriptions.map((subscription) => (
                        <li key={subscription.subscription_id}>
                          <code>{subscription.subscriber_agent_id}</code>
                          <button
                            className="text-button danger-text"
                            type="button"
                            onClick={() =>
                              void unsubscribeTopic(subscription.subscription_id)
                            }
                          >
                            Remove
                          </button>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="surface-help">No active subscribers.</p>
                  )}
                </div>
                <div>
                  <div className="section-heading">
                    <div>
                      <span className="surface-eyebrow">Retention</span>
                      <h4>Messages</h4>
                    </div>
                    <span className="count-badge">{retained.length}</span>
                  </div>
                  <p className="surface-help">
                    Retained payloads and exact policy metadata remain visible in
                    the inspector.
                  </p>
                </div>
              </div>
            </article>
          ) : null}

          <article className="surface-card">
            <div className="surface-card-header">
              <div>
                <span className="surface-eyebrow">Reliable delivery</span>
                <h3>Pending deliveries</h3>
              </div>
              <span className="count-badge">{pendingDeliveries.length}</span>
            </div>
            <form className="inline-form" onSubmit={loadPending}>
              <input
                aria-label="Pending delivery agent id"
                value={pendingAgentId}
                onChange={(event) => setPendingAgentId(event.target.value)}
                placeholder="Subscriber agent id"
              />
              <button className="button-secondary" type="submit">
                Load
              </button>
            </form>
            {deliveryError ? <div className="error-banner">{deliveryError}</div> : null}
            {pendingDeliveries.length ? (
              <ul className="entity-list">
                {pendingDeliveries.map((delivery) => (
                  <li key={delivery.delivery_id}>
                    <div>
                      <code>{delivery.delivery_id}</code>
                      <small>message {delivery.message_id}</small>
                    </div>
                    <button
                      className="text-button"
                      type="button"
                      onClick={() => void acknowledgeDelivery(delivery.delivery_id)}
                    >
                      Acknowledge
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="surface-help">No pending deliveries loaded.</p>
            )}
          </article>
        </div>
      ) : null}

      {activeView === "events" ? (
        <div className="workspace-stack">
          <div className="workspace-heading">
            <div>
              <p className="workspace-kicker">Diagnostics</p>
              <h2>Event history</h2>
              <p>
                The ledger explains why authoritative runtime transitions happened.
              </p>
            </div>
          </div>

          <article className="surface-card compact-card">
            <form className="lookup-bar" onSubmit={loadEvents}>
              <div>
                <span className="surface-eyebrow">Aggregate filter</span>
                <input
                  aria-label="Aggregate id"
                  value={aggregateId}
                  onChange={(event) => setAggregateId(event.target.value)}
                  placeholder="Optional aggregate id"
                />
              </div>
              <button type="submit">Load Events</button>
            </form>
          </article>

          {eventsError ? <div className="error-banner">{eventsError}</div> : null}

          {events.length ? (
            <ol className="event-timeline">
              {events.map((event) => (
                <li key={event.event_id}>
                  <span className="event-dot" />
                  <div className="event-card">
                    <div className="event-card-header">
                      <strong>{event.event_type}</strong>
                      <time>{new Date(event.occurred_at).toLocaleString()}</time>
                    </div>
                    <div className="event-meta">
                      <code>{event.aggregate_type}</code>
                      <code>{event.aggregate_id}</code>
                    </div>
                  </div>
                </li>
              ))}
            </ol>
          ) : (
            <div className="empty-state">
              <span className="empty-state-mark">E</span>
              <strong>No events loaded</strong>
              <p>Load the ledger globally or filter it to one aggregate.</p>
            </div>
          )}
        </div>
      ) : null}
    </MissionShell>
  );
}
