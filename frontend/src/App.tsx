import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { ListTodo, Package, RadioTower, Target } from "lucide-react";

import {
  AgentRecoverySelectionError,
  createAgentInventoryRefreshCoordinator,
  executeAgentRecovery,
  planAgentRecovery,
} from "./agent-recovery";
import { BilingualLabel } from "./components/bilingual-label";
import { MissionShell, type WorkspaceKey } from "./components/mission-shell";
import { monitorRuntimeHealth, runtimeHealthState } from "./runtime-health";
import {
  createRuntimeInventoryRefreshCoordinator,
  refreshRuntimeProjectionOnce,
  rehydrateRuntimeInventory,
  rehydrateSelectedRuntimeProjection,
  type RuntimeReconnectSelection,
} from "./runtime-rehydration";
import { createRuntimeClient } from "./runtime-client/client";
import {
  createSelectedTaskDetailGate,
  createTaskOperationLock,
  createTaskSnapshotCoordinator,
  isTerminalTaskState,
  monitorTaskProjection,
  observeTaskRun,
  shouldSurfaceRunRequestError,
} from "./task-execution";
import type { components } from "./runtime-client/schema";
import {
  artifactCopy,
  bilingualAria,
  bilingualText,
  channelCopy,
  eventCopy,
  goalCopy,
  inspectorCopy,
  overviewCopy,
  shellCopy,
  taskCopy,
  taskStateCopy,
  validationCopy,
} from "./ui-copy";

type AgentView = components["schemas"]["AgentView"];
type GoalView = components["schemas"]["GoalView"];
type ArtifactView = components["schemas"]["ArtifactView"];
type TaskView = components["schemas"]["TaskView"];
type TaskFeedbackView = components["schemas"]["TaskFeedbackView"];
type TaskEvidenceView = components["schemas"]["TaskEvidenceView"];
type EventView = components["schemas"]["EventView"];
type CommandReceiptView = components["schemas"]["CommandReceiptView"];
type ResourceBindingView = components["schemas"]["ResourceBindingView"];
type KnownWorktreeView = components["schemas"]["KnownWorktreeView"];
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
  if (typeof error === "string") {
    return error;
  }
  if (error instanceof Error) {
    return error.message;
  }
  return JSON.stringify(error);
}

function parseObjectJson(value: string): Record<string, unknown> {
  const parsed: unknown = JSON.parse(value);
  if (!parsed || Array.isArray(parsed) || typeof parsed !== "object") {
    throw new Error(bilingualText(validationCopy.payloadObject));
  }
  return parsed as Record<string, unknown>;
}

function taskOwnsActiveWorktree(state: string): boolean {
  return state === "pending" || state === "running" || state === "cancelling";
}

function reconnectSelectionKey(
  selection: RuntimeReconnectSelection,
): string {
  return selection ? selection.kind + ":" + selection.id : "";
}

function taskEvidenceExplanation(evidence: TaskEvidenceView) {
  const reason =
    typeof evidence.value.reason === "string" && evidence.value.reason.trim()
      ? evidence.value.reason.trim()
      : null;

  switch (evidence.kind) {
    case "adapter.result":
      return taskCopy.evidenceResult;
    case "adapter.cancelled":
      return taskCopy.evidenceCancelled;
    case "adapter.lost":
      return taskCopy.evidenceLost;
    case "adapter.start_rejected":
      return reason
        ? {
            zh: taskCopy.evidenceStartRejected.zh + "：" + reason,
            en: taskCopy.evidenceStartRejected.en + ": " + reason,
          }
        : taskCopy.evidenceStartRejected;
    case "operator.external_effect_quiescent":
      return reason
        ? {
            zh: taskCopy.evidenceOperatorReconcile.zh + "：" + reason,
            en: taskCopy.evidenceOperatorReconcile.en + ": " + reason,
          }
        : taskCopy.evidenceOperatorReconcile;
    default:
      return {
        zh: taskCopy.evidenceGeneric.zh + "：" + evidence.kind,
        en: taskCopy.evidenceGeneric.en + ": " + evidence.kind,
      };
  }
}

export function App() {
  const client = useMemo(() => createRuntimeClient(window.location.origin), []);
  const refreshAgentInventory = useMemo(
    () => createAgentInventoryRefreshCoordinator<AgentView>(),
    [],
  );
  const runRequestLock = useMemo(() => createTaskOperationLock(), []);
  const cancelRequestLock = useMemo(() => createTaskOperationLock(), []);
  const taskSnapshotCoordinator = useMemo(
    () => createTaskSnapshotCoordinator<TaskView>(),
    [],
  );
  const selectedTaskDetailGate = useMemo(
    () => createSelectedTaskDetailGate(),
    [],
  );
  const selectedTaskFeedbackGate = useMemo(
    () => createSelectedTaskDetailGate(),
    [],
  );
  const selectedTaskEvidenceGate = useMemo(
    () => createSelectedTaskDetailGate(),
    [],
  );
  const selectedGoalDetailGate = useMemo(
    () => createSelectedTaskDetailGate(),
    [],
  );
  const selectedArtifactDetailGate = useMemo(
    () => createSelectedTaskDetailGate(),
    [],
  );
  const selectedTopicDetailGate = useMemo(
    () => createSelectedTaskDetailGate(),
    [],
  );
  const runtimeInventoryRefreshCoordinator = useMemo(
    () => createRuntimeInventoryRefreshCoordinator(),
    [],
  );
  const manualRuntimeRefreshLock = useRef(false);
  const [health, setHealth] = useState<unknown>({ status: "loading" });
  const currentHealthState = runtimeHealthState(health);
  const [activeView, setActiveView] = useState<WorkspaceKey>("overview");
  const activeViewRef = useRef<WorkspaceKey>("overview");
  activeViewRef.current = activeView;
  const [agents, setAgents] = useState<AgentView[]>([]);
  const [agentInventoryFresh, setAgentInventoryFresh] = useState(false);
  const [goals, setGoals] = useState<GoalView[]>([]);
  const [tasks, setTasks] = useState<TaskView[]>([]);
  const [artifacts, setArtifacts] = useState<ArtifactView[]>([]);
  const [topics, setTopics] = useState<TopicView[]>([]);
  const [knownWorktrees, setKnownWorktrees] = useState<KnownWorktreeView[]>([]);
  const [knownWorktreeError, setKnownWorktreeError] = useState("");
  const [inventoryError, setInventoryError] = useState("");
  const [isRefreshingRuntimeProjection, setIsRefreshingRuntimeProjection] =
    useState(false);

  const [goalTitle, setGoalTitle] = useState("Ship reliable local agent runtime");
  const [goalAcceptanceCriteria, setGoalAcceptanceCriteria] = useState(
    "The intended outcome is explicit and Tasks can bind to it.",
  );
  const [goalId, setGoalId] = useState("");
  const selectedGoalIdRef = useRef("");
  const [goal, setGoal] = useState<GoalView | null>(null);
  const [goalTasks, setGoalTasks] = useState<TaskView[]>([]);
  const [goalMutation, setGoalMutation] =
    useState<CommandReceiptView | null>(null);
  const [goalError, setGoalError] = useState("");

  const [taskId, setTaskId] = useState("");
  const selectedTaskIdRef = useRef("");
  const [task, setTask] = useState<TaskView | null>(null);
  const [taskWorktree, setTaskWorktree] = useState<ResourceBindingView | null>(null);
  const [taskFeedback, setTaskFeedback] = useState<TaskFeedbackView[]>([]);
  const [taskFeedbackError, setTaskFeedbackError] = useState("");
  const [taskEvidence, setTaskEvidence] = useState<TaskEvidenceView | null>(null);
  const [taskEvidenceError, setTaskEvidenceError] = useState("");
  const [taskError, setTaskError] = useState("");
  const [taskActionMessage, setTaskActionMessage] = useState("");
  const [reconcileReason, setReconcileReason] = useState("");
  const [reconcileConfirmed, setReconcileConfirmed] = useState(false);
  const [provisionGoalId, setProvisionGoalId] = useState("");
  const [provisionTitle, setProvisionTitle] = useState("");
  const [provisionWorktree, setProvisionWorktree] = useState("");
  const [provisionAgentId, setProvisionAgentId] = useState("");
  const [recoveryAgentId, setRecoveryAgentId] = useState("");
  const [isProvisioning, setIsProvisioning] = useState(false);
  const [isRecoveringAgent, setIsRecoveringAgent] = useState(false);
  const [runRequestTaskIds, setRunRequestTaskIds] = useState<string[]>([]);
  const [cancelRequestTaskIds, setCancelRequestTaskIds] = useState<string[]>([]);

  const [artifactTaskId, setArtifactTaskId] = useState("");
  const [artifactName, setArtifactName] = useState("report.md");
  const [artifactKind, setArtifactKind] = useState("file");
  const [artifactLocator, setArtifactLocator] = useState("E:/worktree/report.md");
  const [artifactId, setArtifactId] = useState("");
  const selectedArtifactProjectionRef = useRef<RuntimeReconnectSelection>(null);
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
  const selectedTopicIdRef = useRef("");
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
    let monitoring = true;

    void monitorRuntimeHealth({
      fetchHealth: async (signal) => {
        const { data, error } = await client.GET("/health", { signal });
        if (error) {
          throw new Error(errorText(error));
        }
        if (!data || data.ready !== true) {
          throw new Error("Runtime health endpoint is not ready");
        }
        return data;
      },
      onReady: setHealth,
      onUnavailable: (error) =>
        setHealth({
          ready: false,
          status: "unavailable",
          message: error.message,
        }),
      shouldContinue: () => monitoring,
      pollIntervalMs: 2500,
      requestTimeoutMs: 1500,
    });

    return () => {
      monitoring = false;
    };
  }, [client]);

  function currentReconnectSelection(): RuntimeReconnectSelection {
    if (activeViewRef.current === "goals" && selectedGoalIdRef.current) {
      return { kind: "goal", id: selectedGoalIdRef.current };
    }
    if (activeViewRef.current === "artifacts") {
      return selectedArtifactProjectionRef.current;
    }
    if (activeViewRef.current === "channels" && selectedTopicIdRef.current) {
      return { kind: "channel", id: selectedTopicIdRef.current };
    }
    return null;
  }

  async function refreshCurrentSelectedProjection(): Promise<void> {
    if (
      activeViewRef.current === "tasks" &&
      selectedTaskIdRef.current
    ) {
      const selectedId = selectedTaskIdRef.current;
      const shouldCommit = () =>
        activeViewRef.current === "tasks" &&
        selectedTaskIdRef.current === selectedId &&
        manualRuntimeRefreshLock.current;

      const snapshot = await observeAuthoritativeTaskSnapshot(
        selectedId,
        undefined,
        shouldCommit,
      );

      if (!shouldCommit()) {
        return;
      }

      await Promise.all([
        loadTaskFeedback(selectedId),
        loadTaskEvidence(selectedId),
        taskOwnsActiveWorktree(snapshot.state)
          ? loadTaskWorktree(selectedId)
          : Promise.resolve(clearSelectedTaskWorktree()),
      ]);
      return;
    }

    const capturedSelection = currentReconnectSelection();
    await rehydrateSelectedRuntimeProjection({
      capturedSelection,
      currentSelection: currentReconnectSelection,
      shouldContinue: () => manualRuntimeRefreshLock.current,
      refresh: async (selection, shouldCommit) => {
        if (selection.kind === "goal") {
          return await loadGoal(selection.id, shouldCommit);
        }
        if (selection.kind === "artifact") {
          return await loadArtifact(selection.id, shouldCommit);
        }
        if (selection.kind === "task-artifacts") {
          return await loadTaskArtifacts(selection.id, shouldCommit);
        }
        return await loadTopic(selection.id, shouldCommit);
      },
    });
  }

  async function refreshRuntimeProjection() {
    if (
      currentHealthState !== "ready" ||
      manualRuntimeRefreshLock.current
    ) {
      return;
    }

    manualRuntimeRefreshLock.current = true;
    setIsRefreshingRuntimeProjection(true);

    try {
      await refreshRuntimeProjectionOnce({
        refreshInventory: () =>
          refreshInventories(() => manualRuntimeRefreshLock.current),
        refreshSelected: refreshCurrentSelectedProjection,
        shouldContinue: () => manualRuntimeRefreshLock.current,
      });
    } finally {
      manualRuntimeRefreshLock.current = false;
      setIsRefreshingRuntimeProjection(false);
    }
  }

  useEffect(() => {
    if (currentHealthState !== "ready") {
      return;
    }

    let rehydrating = true;
    const capturedSelection = currentReconnectSelection();

    void (async () => {
      const rehydrated = await rehydrateRuntimeInventory({
        refresh: () => refreshInventories(() => rehydrating),
        shouldContinue: () => rehydrating,
        retryDelayMs: 250,
        maxAttempts: 3,
      });

      if (!rehydrated || !rehydrating) {
        return;
      }

      await rehydrateSelectedRuntimeProjection({
        capturedSelection,
        currentSelection: currentReconnectSelection,
        shouldContinue: () => rehydrating,
        refresh: async (selection, shouldCommit) => {
          if (selection.kind === "goal") {
            return await loadGoal(selection.id, shouldCommit);
          }
          if (selection.kind === "artifact") {
            return await loadArtifact(selection.id, shouldCommit);
          }
          if (selection.kind === "task-artifacts") {
            return await loadTaskArtifacts(selection.id, shouldCommit);
          }
          return await loadTopic(selection.id, shouldCommit);
        },
      });
    })();

    return () => {
      rehydrating = false;
    };
  }, [currentHealthState]);

  const selectedTaskHasLocalOperation =
    task !== null &&
    (runRequestTaskIds.includes(task.task_id) ||
      cancelRequestTaskIds.includes(task.task_id));

  useEffect(() => {
    if (
      activeView !== "tasks" ||
      task === null ||
      isTerminalTaskState(task.state) ||
      selectedTaskHasLocalOperation
    ) {
      return;
    }

    const monitoredTaskId = task.task_id;
    let monitoring = true;

    void monitorTaskProjection<TaskView>({
      fetchTask: () =>
        observeAuthoritativeTaskSnapshot(
          monitoredTaskId,
          (snapshot) => {
            if (isTerminalTaskState(snapshot.state)) {
              clearSelectedTaskWorktree();
              void Promise.all([
                loadTaskFeedback(monitoredTaskId),
                loadTaskEvidence(monitoredTaskId),
              ]);
            } else {
              void loadTaskFeedback(monitoredTaskId);
            }
          },
          () =>
            monitoring && selectedTaskIdRef.current === monitoredTaskId,
        ),
      onSnapshot: () => {},
      onTerminal: () => {},
      onObservationError: () => {},
      shouldContinue: () =>
        monitoring && selectedTaskIdRef.current === monitoredTaskId,
      pollIntervalMs: 1500,
      observationTimeoutMs: 1500,
    });

    return () => {
      monitoring = false;
    };
  }, [
    activeView,
    task?.task_id,
    task?.state,
    selectedTaskHasLocalOperation,
  ]);

  async function refreshInventories(
    shouldCommit: () => boolean = () => true,
  ): Promise<boolean> {
    setInventoryError("");
    const runtimeInventoryTicket = runtimeInventoryRefreshCoordinator.begin();
    const canCommit = () =>
      runtimeInventoryRefreshCoordinator.canCommit(
        runtimeInventoryTicket,
        shouldCommit,
      );
    const taskInventoryTicket = taskSnapshotCoordinator.beginInventory();
    const worktreesPromise: Promise<{
      data: KnownWorktreeView[];
      error: unknown | null;
    }> = client.GET("/worktrees").then(
      (response) => ({
        data: response.data ?? [],
        error: null,
      }),
      (error: unknown) => ({
        data: [],
        error,
      }),
    );

    const [
      agentsError,
      goalsResponse,
      tasksResponse,
      artifactsResponse,
      topicsResponse,
      worktreesResponse,
    ] = await Promise.all([
      refreshAgents(canCommit).then(
        () => null,
        (error: unknown) => error,
      ),
      client.GET("/goals"),
      client.GET("/tasks"),
      client.GET("/artifacts"),
      client.GET("/topics"),
      worktreesPromise,
    ]);

    if (!canCommit()) {
      return false;
    }

    if (!tasksResponse.error) {
      setTasks((current) =>
        taskSnapshotCoordinator.mergeInventory(
          taskInventoryTicket,
          tasksResponse.data ?? [],
          current,
        ),
      );
    }

    if (!worktreesResponse.error) {
      setKnownWorktrees(worktreesResponse.data ?? []);
      setKnownWorktreeError("");
    } else {
      setKnownWorktreeError(errorText(worktreesResponse.error));
    }

    const error =
      agentsError ??
      goalsResponse.error ??
      tasksResponse.error ??
      artifactsResponse.error ??
      topicsResponse.error;

    if (error) {
      setInventoryError(errorText(error));
      return false;
    }

    setGoals(goalsResponse.data ?? []);
    setArtifacts(artifactsResponse.data ?? []);
    setTopics(topicsResponse.data ?? []);
    return true;
  }

  async function refreshAgents(
    shouldCommit: () => boolean = () => true,
  ) {
    await refreshAgentInventory(
      async () => {
        const { data, error } = await client.GET("/agents");
        if (error) {
          throw new Error(errorText(error));
        }
        return data ?? [];
      },
      setAgents,
      setAgentInventoryFresh,
      shouldCommit,
    );
  }

  function agentName(agentId: string) {
    return agents.find((item) => item.agent_id === agentId)?.name ?? agentId;
  }

  async function loadTaskWorktree(id: string) {
    const ticket = selectedTaskDetailGate.begin(id);
    const { data, error } = await client.GET("/tasks/{task_id}/worktree", {
      params: { path: { task_id: id } },
    });

    if (!selectedTaskDetailGate.canCommit(ticket, selectedTaskIdRef.current)) {
      return data ?? null;
    }

    if (error) {
      setTaskWorktree(null);
      return null;
    }
    setTaskWorktree(data ?? null);
    return data ?? null;
  }

  function clearSelectedTaskWorktree() {
    selectedTaskDetailGate.invalidate();
    setTaskWorktree(null);
  }

  async function loadTaskFeedback(id: string) {
    const ticket = selectedTaskFeedbackGate.begin(id);
    const { data, error } = await client.GET("/tasks/{task_id}/feedback", {
      params: { path: { task_id: id } },
    });

    if (!selectedTaskFeedbackGate.canCommit(ticket, selectedTaskIdRef.current)) {
      return;
    }

    if (error) {
      setTaskFeedback([]);
      setTaskFeedbackError(errorText(error));
      return;
    }

    setTaskFeedback(data ?? []);
    setTaskFeedbackError("");
  }

  function clearSelectedTaskFeedback() {
    selectedTaskFeedbackGate.invalidate();
    setTaskFeedback([]);
    setTaskFeedbackError("");
  }

  async function loadTaskEvidence(id: string): Promise<TaskEvidenceView | null> {
    const ticket = selectedTaskEvidenceGate.begin(id);
    const { data, error } = await client.GET("/tasks/{task_id}/evidence", {
      params: { path: { task_id: id } },
    });

    if (!selectedTaskEvidenceGate.canCommit(ticket, selectedTaskIdRef.current)) {
      return data ?? null;
    }

    if (error) {
      setTaskEvidence(null);
      setTaskEvidenceError(errorText(error));
      return null;
    }

    setTaskEvidence(data ?? null);
    setTaskEvidenceError("");
    return data ?? null;
  }

  function clearSelectedTaskEvidence() {
    selectedTaskEvidenceGate.invalidate();
    setTaskEvidence(null);
    setTaskEvidenceError("");
  }

  async function loadGoal(
    id: string,
    shouldCommit: () => boolean = () => true,
  ): Promise<boolean> {
    const ticket = selectedGoalDetailGate.begin(id);
    selectedGoalIdRef.current = id;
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

    if (
      !selectedGoalDetailGate.canCommit(ticket, selectedGoalIdRef.current) ||
      !shouldCommit()
    ) {
      return false;
    }

    const error = goalResponse.error ?? tasksResponse.error;
    if (error) {
      setGoalError(errorText(error));
      setGoal(null);
      setGoalTasks([]);
      return false;
    }

    setGoal(goalResponse.data ?? null);
    setGoalTasks(tasksResponse.data ?? []);
    return true;
  }

  async function createGoal(event: FormEvent) {
    event.preventDefault();
    setGoalError("");
    setGoalMutation(null);

    const title = goalTitle.trim();
    const acceptanceCriteria = goalAcceptanceCriteria.trim();
    if (!title || !acceptanceCriteria) {
      setGoalError(bilingualText(validationCopy.goalRequired));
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
      setGoalError(bilingualText(validationCopy.goalIdRequired));
      return;
    }
    await loadGoal(id);
  }

  async function fetchTaskSnapshot(id: string): Promise<TaskView> {
    const { data, error } = await client.GET("/tasks/{task_id}", {
      params: { path: { task_id: id } },
    });
    if (error) {
      throw new Error(errorText(error));
    }
    if (!data) {
      throw new Error("Runtime returned no Task snapshot");
    }
    return data;
  }

  function commitTaskSnapshot(snapshot: TaskView) {
    setTasks((current) => {
      const found = current.some((item) => item.task_id === snapshot.task_id);
      return found
        ? current.map((item) =>
            item.task_id === snapshot.task_id ? snapshot : item,
          )
        : [snapshot, ...current];
    });
    setTask((current) =>
      selectedTaskIdRef.current === snapshot.task_id ? snapshot : current,
    );
  }

  async function observeAuthoritativeTaskSnapshot(
    id: string,
    onCommitted?: (task: TaskView) => void,
    shouldCommit?: () => boolean,
  ): Promise<TaskView> {
    for (let attempt = 0; attempt < 3; attempt += 1) {
      const result = await taskSnapshotCoordinator.observe(
        id,
        () => fetchTaskSnapshot(id),
        (snapshot) => {
          commitTaskSnapshot(snapshot);
          onCommitted?.(snapshot);
        },
        shouldCommit,
      );
      if (result.committed) {
        return result.task;
      }
    }
    throw new Error(`Task observation for ${id} was repeatedly superseded`);
  }

  async function loadTask(id: string) {
    setTaskError("");
    setTask(null);
    clearSelectedTaskWorktree();
    clearSelectedTaskFeedback();
    clearSelectedTaskEvidence();
    setTaskId(id);
    selectedTaskIdRef.current = id;

    let loadedTask: TaskView;
    try {
      loadedTask = await observeAuthoritativeTaskSnapshot(id);
    } catch (error) {
      if (selectedTaskIdRef.current === id) {
        setTaskError(errorText(error));
      }
      return;
    }

    if (selectedTaskIdRef.current !== id) {
      return;
    }

    await Promise.all([
      loadTaskFeedback(id),
      loadTaskEvidence(id),
      taskOwnsActiveWorktree(loadedTask.state)
        ? loadTaskWorktree(id)
        : Promise.resolve(clearSelectedTaskWorktree()),
    ]);
    setReconcileReason("");
    setReconcileConfirmed(false);
  }

  async function lookupTask(event: FormEvent) {
    event.preventDefault();
    const id = taskId.trim();
    if (!id) {
      setTaskError(bilingualText(validationCopy.taskIdRequired));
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
      setTaskError(bilingualText(validationCopy.provisioningRequired));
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
      setTaskError(bilingualText(validationCopy.provisionMissingTaskId));
      return;
    }

    setTaskActionMessage(
      taskCopy.provisioned.zh + " · " + taskCopy.provisioned.en,
    );
    setProvisionTitle("");
    await refreshInventories();
    await loadTask(createdTaskId);
  }

  async function recoverRunnableAgent() {
    setTaskError("");
    setTaskActionMessage("");
    setIsRecoveringAgent(true);

    try {
      const recoveredAgentId = await executeAgentRecovery(
        planAgentRecovery(agents),
        recoveryAgentId,
        {
          createAgent: async () => {
            const { data, error } = await client.POST("/agents", {
              body: { name: "Local Runtime Agent" },
            });
            if (error) {
              throw new Error(errorText(error));
            }

            const createdAgentId = data?.result.agent_id;
            if (typeof createdAgentId !== "string") {
              throw new Error(
                bilingualText(taskCopy.agentRecoveryMissingAgentId),
              );
            }
            return createdAgentId;
          },
          configureAgent: async (agentId) => {
            const { error } = await client.POST("/agents/{agent_id}/configure", {
              params: { path: { agent_id: agentId } },
              body: {},
            });
            if (error) {
              throw new Error(errorText(error));
            }
          },
          activateAgent: async (agentId) => {
            const { error } = await client.POST("/agents/{agent_id}/activate", {
              params: { path: { agent_id: agentId } },
              body: {},
            });
            if (error) {
              throw new Error(errorText(error));
            }
          },
          refreshAgents,
        },
      );

      if (recoveredAgentId) {
        setProvisionAgentId(recoveredAgentId);
        setRecoveryAgentId("");
        setTaskActionMessage(
          taskCopy.agentRecoveryCompleted.zh +
            " · " +
            taskCopy.agentRecoveryCompleted.en,
        );
      }
    } catch (error) {
      setTaskError(
        error instanceof AgentRecoverySelectionError
          ? bilingualText(taskCopy.agentRecoverySelectionRequired)
          : error instanceof Error
            ? error.message
            : errorText(error),
      );
    } finally {
      setIsRecoveringAgent(false);
    }
  }

  async function abandonTask() {
    if (!task) {
      return;
    }
    const abandonedTaskId = task.task_id;
    taskSnapshotCoordinator.invalidate(abandonedTaskId);
    setTaskError("");
    setTaskActionMessage("");

    const { data, error } = await client.POST("/tasks/{task_id}/abandon", {
      params: { path: { task_id: abandonedTaskId } },
      body: {},
    });
    if (error) {
      setTaskError(errorText(error));
      return;
    }

    if (data) {
      taskSnapshotCoordinator.commitAuthoritative(data, commitTaskSnapshot);
    }
    if (selectedTaskIdRef.current === abandonedTaskId) {
      clearSelectedTaskWorktree();
      clearSelectedTaskEvidence();
    }
    setTaskActionMessage(
      taskCopy.abandoned.zh + " · " + taskCopy.abandoned.en,
    );
    await refreshInventories();
  }

  async function runTask() {
    if (!task) {
      return;
    }

    const runningTaskId = task.task_id;
    if (!runRequestLock.acquire(runningTaskId)) {
      return;
    }
    taskSnapshotCoordinator.invalidate(runningTaskId);
    setTaskError("");
    setTaskActionMessage(
      taskCopy.runningRequest.zh + " · " + taskCopy.runningRequest.en,
    );
    setRunRequestTaskIds(runRequestLock.snapshot());

    try {
      const result = await observeTaskRun<TaskView>({
        startRun: async () => {
          const { error } = await client.POST("/tasks/{task_id}/run", {
            params: { path: { task_id: runningTaskId } },
          });
          if (error) {
            throw new Error(errorText(error));
          }
        },
        fetchTask: () => observeAuthoritativeTaskSnapshot(runningTaskId),
        commitTask: () => {},
      });

      if (selectedTaskIdRef.current === runningTaskId) {
        await Promise.all([
          loadTaskFeedback(runningTaskId),
          loadTaskEvidence(runningTaskId),
          taskOwnsActiveWorktree(result.task.state)
            ? loadTaskWorktree(runningTaskId)
            : Promise.resolve(clearSelectedTaskWorktree()),
        ]);
      }

      const authoritativeState = result.task.state;
      if (authoritativeState === "failed") {
        setTaskError("");
        setTaskActionMessage(
          taskCopy.failureRecorded.zh + " · " + taskCopy.failureRecorded.en,
        );
      } else if (
        shouldSurfaceRunRequestError(
          authoritativeState,
          result.requestError,
        )
      ) {
        setTaskError(errorText(result.requestError));
        setTaskActionMessage("");
      } else if (
        authoritativeState !== "cancelled" &&
        authoritativeState !== "cancelling"
      ) {
        setTaskActionMessage(
          taskCopy.runCompleted.zh + " · " + taskCopy.runCompleted.en,
        );
      }

      await refreshInventories();
    } catch (error) {
      setTaskError(errorText(error));
      setTaskActionMessage("");
    } finally {
      runRequestLock.release(runningTaskId);
      setRunRequestTaskIds(runRequestLock.snapshot());
    }
  }

  async function cancelTask() {
    if (!task) {
      return;
    }
    const cancellingTaskId = task.task_id;
    if (!cancelRequestLock.acquire(cancellingTaskId)) {
      return;
    }
    setCancelRequestTaskIds(cancelRequestLock.snapshot());
    taskSnapshotCoordinator.invalidate(cancellingTaskId);
    setTaskError("");
    setTaskActionMessage(
      taskCopy.cancelRequested.zh + " · " + taskCopy.cancelRequested.en,
    );

    try {
      const { data, error } = await client.POST("/tasks/{task_id}/cancel", {
        params: { path: { task_id: cancellingTaskId } },
      });
      if (error) {
        try {
          await observeAuthoritativeTaskSnapshot(cancellingTaskId);
        } catch {
          // Preserve the transport error below when authoritative reread also fails.
        }
        setTaskError(errorText(error));
        setTaskActionMessage("");
        return;
      }
      const cancelledTask = data ?? null;
      if (cancelledTask) {
        taskSnapshotCoordinator.commitAuthoritative(
          cancelledTask,
          commitTaskSnapshot,
        );
      }
      if (selectedTaskIdRef.current === cancellingTaskId) {
        await Promise.all([
          loadTaskFeedback(cancellingTaskId),
          loadTaskEvidence(cancellingTaskId),
          cancelledTask && taskOwnsActiveWorktree(cancelledTask.state)
            ? loadTaskWorktree(cancellingTaskId)
            : Promise.resolve(clearSelectedTaskWorktree()),
        ]);
      }
      setTaskActionMessage(
        taskCopy.cancelCompleted.zh + " · " + taskCopy.cancelCompleted.en,
      );
      await refreshInventories();
    } finally {
      cancelRequestLock.release(cancellingTaskId);
      setCancelRequestTaskIds(cancelRequestLock.snapshot());
    }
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
      setTaskError(bilingualText(taskCopy.reconcileStateError));
      return;
    }

    const reason = reconcileReason.trim();
    if (!reconcileConfirmed) {
      setTaskError(bilingualText(taskCopy.reconcileConfirmError));
      return;
    }
    if (!reason) {
      setTaskError(bilingualText(taskCopy.reconcileReasonError));
      return;
    }

    const reconcilingTaskId = task.task_id;
    taskSnapshotCoordinator.invalidate(reconcilingTaskId);
    setTaskError("");
    setTaskActionMessage(bilingualText(taskCopy.reconcileInProgress));

    const { data, error } = await client.POST("/tasks/{task_id}/reconcile", {
      params: { path: { task_id: reconcilingTaskId } },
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

    if (data) {
      taskSnapshotCoordinator.commitAuthoritative(data, commitTaskSnapshot);
    }

    try {
      await observeAuthoritativeTaskSnapshot(reconcilingTaskId);
    } catch (refreshError) {
      setTaskError(
        bilingualText(taskCopy.reconcileRefreshFailed) +
          ": " +
          errorText(refreshError),
      );
      setTaskActionMessage("");
      return;
    }

    if (selectedTaskIdRef.current === reconcilingTaskId) {
      clearSelectedTaskWorktree();
      await Promise.all([
        loadTaskFeedback(reconcilingTaskId),
        loadTaskEvidence(reconcilingTaskId),
      ]);
    }
    setReconcileReason("");
    setReconcileConfirmed(false);
    setTaskActionMessage(bilingualText(taskCopy.reconcileCompleted));
    await refreshInventories();
  }

  async function loadTaskArtifacts(
    id: string,
    shouldCommit: () => boolean = () => true,
  ): Promise<boolean> {
    const selection: RuntimeReconnectSelection = {
      kind: "task-artifacts",
      id,
    };
    const key = reconnectSelectionKey(selection);
    const ticket = selectedArtifactDetailGate.begin(key);
    selectedArtifactProjectionRef.current = selection;
    setArtifactTaskId(id);

    const { data, error } = await client.GET("/tasks/{task_id}/artifacts", {
      params: { path: { task_id: id } },
    });

    if (
      !selectedArtifactDetailGate.canCommit(
        ticket,
        reconnectSelectionKey(selectedArtifactProjectionRef.current),
      ) ||
      !shouldCommit()
    ) {
      return false;
    }

    if (error) {
      setArtifactError(errorText(error));
      setTaskArtifacts([]);
      return false;
    }
    setTaskArtifacts(data ?? []);
    return true;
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
      setArtifactError(bilingualText(validationCopy.artifactRequired));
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

  async function loadArtifact(
    id: string,
    shouldCommit: () => boolean = () => true,
  ): Promise<boolean> {
    const selection: RuntimeReconnectSelection = { kind: "artifact", id };
    const key = reconnectSelectionKey(selection);
    const ticket = selectedArtifactDetailGate.begin(key);
    selectedArtifactProjectionRef.current = selection;
    setArtifactError("");
    setArtifactId(id);

    const { data, error } = await client.GET("/artifacts/{artifact_id}", {
      params: { path: { artifact_id: id } },
    });

    if (
      !selectedArtifactDetailGate.canCommit(
        ticket,
        reconnectSelectionKey(selectedArtifactProjectionRef.current),
      ) ||
      !shouldCommit()
    ) {
      return false;
    }

    if (error) {
      setArtifactError(errorText(error));
      setArtifact(null);
      return false;
    }
    setArtifact(data ?? null);
    return true;
  }

  async function inspectArtifact(event: FormEvent) {
    event.preventDefault();

    const id = artifactId.trim();
    if (!id) {
      setArtifactError(bilingualText(validationCopy.artifactIdRequired));
      return;
    }

    await loadArtifact(id);
  }

  async function inspectTaskArtifacts(event: FormEvent) {
    event.preventDefault();
    setArtifactError("");

    const id = artifactTaskId.trim();
    if (!id) {
      setArtifactError(bilingualText(validationCopy.taskIdRequired));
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

  async function loadTopic(
    id: string,
    shouldCommit: () => boolean = () => true,
  ): Promise<boolean> {
    const ticket = selectedTopicDetailGate.begin(id);
    selectedTopicIdRef.current = id;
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

    if (
      !selectedTopicDetailGate.canCommit(ticket, selectedTopicIdRef.current) ||
      !shouldCommit()
    ) {
      return false;
    }

    const error =
      topicResponse.error ??
      subscriptionsResponse.error ??
      retainedResponse.error ??
      deadlineResponse.error;

    if (error) {
      setTopicError(errorText(error));
      return false;
    }

    setTopic(topicResponse.data ?? null);
    setSubscriptions(subscriptionsResponse.data ?? []);
    setRetained(retainedResponse.data ?? []);
    setDeadline(deadlineResponse.data ?? null);
    return true;
  }

  async function createTopic(event: FormEvent) {
    event.preventDefault();
    setTopicError("");
    setTopicMutation(null);

    const topicDepth = Number(depth);
    if (!Number.isInteger(topicDepth) || topicDepth <= 0) {
      setTopicError(bilingualText(validationCopy.topicDepth));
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
      setTopicError(bilingualText(validationCopy.topicIdRequired));
      return;
    }
    await loadTopic(id);
  }

  async function subscribeTopic(event: FormEvent) {
    event.preventDefault();
    const id = topicId.trim();
    const agentId = subscriberAgentId.trim();
    if (!id || !agentId) {
      setTopicError(bilingualText(validationCopy.subscriberRequired));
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
      setTopicError(bilingualText(validationCopy.topicIdRequired));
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
      setDeliveryError(bilingualText(validationCopy.deliveryAgentRequired));
      return;
    }
    await refreshPending(agentId);
  }

  async function acknowledgeDelivery(deliveryId: string) {
    const agentId = pendingAgentId.trim();
    if (!agentId) {
      setDeliveryError(bilingualText(validationCopy.deliveryAgentRequired));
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

  const healthReady = currentHealthState === "ready";

  const activeAgents = agents.filter((item) => item.state === "active");
  const agentRecoveryPlan = planAgentRecovery(agents);
  const recoveryCandidates =
    agentRecoveryPlan.kind === "existing" ? agentRecoveryPlan.candidates : [];
  const recoveryNeedsSelection = recoveryCandidates.length > 1;
  const recoveryReady =
    agentInventoryFresh &&
    (agentRecoveryPlan.kind === "bootstrap" ||
      (agentRecoveryPlan.kind === "existing" &&
        (recoveryCandidates.length === 1 || !!recoveryAgentId.trim())));
  const provisionNeedsAgentSelection = activeAgents.length > 1;
  const provisionBlockedNoActive = agents.length > 0 && activeAgents.length === 0;
  const provisionReady =
    !!provisionGoalId.trim() &&
    !!provisionTitle.trim() &&
    !!provisionWorktree.trim() &&
    agentInventoryFresh &&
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

  const inspectorHint = inspectorCopy.hints[activeView];

  return (
    <MissionShell
      activeView={activeView}
      health={health}
      inspector={
        <>
          <div className="inspector-section">
            <div className="inspector-section-title">
              <span>
                <BilingualLabel copy={inspectorCopy.currentProjection} compact />
              </span>
              <code>{activeView}</code>
            </div>
            {inspectorValue ? (
              <JsonBlock value={inspectorValue} />
            ) : (
              <div className="inspector-empty">
                <strong>
                  <BilingualLabel copy={inspectorCopy.noProjection} />
                </strong>
                <span>
                  {inspectorCopy.noProjectionDescription.zh}
                  <span className="copy-en-line">
                    {inspectorCopy.noProjectionDescription.en}
                  </span>
                </span>
              </div>
            )}
          </div>
          <div className="inspector-footnote">
            {inspectorHint.zh}
            <span className="copy-en-line">{inspectorHint.en}</span>
          </div>
        </>
      }
      onViewChange={setActiveView}
      onRefresh={() => void refreshRuntimeProjection()}
      refreshDisabled={currentHealthState !== "ready"}
      isRefreshing={isRefreshingRuntimeProjection}
    >
      {inventoryError ? <div className="error-banner">{inventoryError}</div> : null}
      {activeView === "overview" ? (
        <div className="workspace-stack workspace-overview">
          <div className="overview-hero">
            <div className="workspace-hero overview-hero-copy">
              <p className="workspace-kicker">
                <BilingualLabel copy={overviewCopy.kicker} compact />
              </p>
              <h2>
                <span className="overview-headline-line">{overviewCopy.title.zhLead}</span>
                <span className="overview-headline-line">{overviewCopy.title.zhTail}</span>
                <span className="overview-title-en">{overviewCopy.title.en}</span>
              </h2>
              <p>
                {overviewCopy.description.zh}
                <span className="copy-en-line">{overviewCopy.description.en}</span>
              </p>
            </div>
            <div className="overview-system-art" aria-hidden="true">
              <div className="overview-system-core">
                <span>R</span>
                <small>RUNTIME</small>
              </div>
              <span className="overview-system-node node-a">GOAL</span>
              <span className="overview-system-node node-b">TASK</span>
              <span className="overview-system-node node-c">CHANNEL</span>
              <span className="overview-system-node node-d">ARTIFACT</span>
              <span className="overview-system-axis axis-x" />
              <span className="overview-system-axis axis-y" />
            </div>
          </div>

          <div className="overview-grid">
            <button
              className="overview-card"
              onClick={() => setActiveView("goals")}
              type="button"
            >
              <span className="overview-card-index">01</span>
              <span className="overview-card-glyph" aria-hidden="true"><Target size={20} strokeWidth={1.65} /></span>
              <strong>
                <BilingualLabel copy={overviewCopy.cards.goals.title} />
              </strong>
              <p>
                {overviewCopy.cards.goals.description.zh}
                <span className="copy-en-line">
                  {overviewCopy.cards.goals.description.en}
                </span>
              </p>
              <span className="overview-card-link">
                {overviewCopy.open.zh} / {overviewCopy.open.en} →
              </span>
            </button>
            <button
              className="overview-card"
              onClick={() => setActiveView("tasks")}
              type="button"
            >
              <span className="overview-card-index">02</span>
              <span className="overview-card-glyph" aria-hidden="true"><ListTodo size={20} strokeWidth={1.65} /></span>
              <strong>
                <BilingualLabel copy={overviewCopy.cards.tasks.title} />
              </strong>
              <p>
                {overviewCopy.cards.tasks.description.zh}
                <span className="copy-en-line">
                  {overviewCopy.cards.tasks.description.en}
                </span>
              </p>
              <span className="overview-card-link">
                {overviewCopy.open.zh} / {overviewCopy.open.en} →
              </span>
            </button>
            <button
              className="overview-card"
              onClick={() => setActiveView("channels")}
              type="button"
            >
              <span className="overview-card-index">03</span>
              <span className="overview-card-glyph" aria-hidden="true"><RadioTower size={20} strokeWidth={1.65} /></span>
              <strong>
                <BilingualLabel copy={overviewCopy.cards.channels.title} />
              </strong>
              <p>
                {overviewCopy.cards.channels.description.zh}
                <span className="copy-en-line">
                  {overviewCopy.cards.channels.description.en}
                </span>
              </p>
              <span className="overview-card-link">
                {overviewCopy.open.zh} / {overviewCopy.open.en} →
              </span>
            </button>
            <button
              className="overview-card"
              onClick={() => setActiveView("artifacts")}
              type="button"
            >
              <span className="overview-card-index">04</span>
              <span className="overview-card-glyph" aria-hidden="true"><Package size={20} strokeWidth={1.65} /></span>
              <strong>
                <BilingualLabel copy={overviewCopy.cards.artifacts.title} />
              </strong>
              <p>
                {overviewCopy.cards.artifacts.description.zh}
                <span className="copy-en-line">
                  {overviewCopy.cards.artifacts.description.en}
                </span>
              </p>
              <span className="overview-card-link">
                {overviewCopy.open.zh} / {overviewCopy.open.en} →
              </span>
            </button>
          </div>

          <div className="workspace-grid two-up">
            <article className="surface-card">
              <div className="surface-card-header">
                <div>
                  <span className="surface-eyebrow">
                    <BilingualLabel copy={overviewCopy.runtime} compact />
                  </span>
                  <h3>
                    <BilingualLabel copy={overviewCopy.localDaemon} />
                  </h3>
                </div>
                <span className={healthReady ? "status-pill success" : currentHealthState === "unavailable" ? "status-pill unavailable" : "status-pill neutral"}>
                  <BilingualLabel
                    compact
                    copy={healthReady ? shellCopy.ready : currentHealthState === "unavailable" ? shellCopy.unavailable : shellCopy.checkingRuntime}
                  />
                </span>
              </div>
              <div className="metric-row">
                <span>
                  <BilingualLabel copy={overviewCopy.authority} compact />
                </span>
                <strong>Runtime Core</strong>
              </div>
              <div className="metric-row">
                <span>
                  <BilingualLabel copy={overviewCopy.schema} compact />
                </span>
                <strong>
                  {health && typeof health === "object" && "schema_version" in health
                    ? String((health as { schema_version?: unknown }).schema_version ?? "—")
                    : "—"}
                </strong>
              </div>
            </article>

            <article className="surface-card principle-card">
              <span className="surface-eyebrow">
                <BilingualLabel copy={overviewCopy.principle} compact />
              </span>
              <blockquote>
                {overviewCopy.principleQuote.zh}
                <span className="copy-en-line">
                  {overviewCopy.principleQuote.en}
                </span>
              </blockquote>
              <p>
                {overviewCopy.principleDescription.zh}
                <span className="copy-en-line">
                  {overviewCopy.principleDescription.en}
                </span>
              </p>
            </article>
          </div>
        </div>
      ) : null}

      {activeView === "goals" ? (
        <div className="workspace-stack workspace-goals">
          <div className="workspace-heading">
            <div>
              <p className="workspace-kicker">
                <BilingualLabel copy={goalCopy.kicker} compact />
              </p>
              <h2>
                <BilingualLabel copy={goalCopy.heading} />
              </h2>
              <p>
                {goalCopy.description.zh}
                <span className="copy-en-line">{goalCopy.description.en}</span>
              </p>
            </div>
          </div>

          <div className="workspace-grid two-up">
            <article className="surface-card">
              <div className="surface-card-header">
                <div>
                  <span className="surface-eyebrow">
                    <BilingualLabel copy={goalCopy.newGoal} compact />
                  </span>
                  <h3>
                    <BilingualLabel copy={goalCopy.createIntent} />
                  </h3>
                </div>
              </div>
              <form className="stacked-form" onSubmit={createGoal}>
                <label>
                  <span>
                    <BilingualLabel copy={goalCopy.title} compact />
                  </span>
                  <input
                    aria-label={bilingualAria(goalCopy.title)}
                    value={goalTitle}
                    onChange={(event) => setGoalTitle(event.target.value)}
                    placeholder={
                      goalCopy.titlePlaceholder.zh +
                      " / " +
                      goalCopy.titlePlaceholder.en
                    }
                  />
                </label>
                <label>
                  <span>
                    <BilingualLabel copy={goalCopy.acceptance} compact />
                  </span>
                  <input
                    aria-label={bilingualAria(goalCopy.acceptance)}
                    value={goalAcceptanceCriteria}
                    onChange={(event) => setGoalAcceptanceCriteria(event.target.value)}
                    placeholder={
                      goalCopy.acceptancePlaceholder.zh +
                      " / " +
                      goalCopy.acceptancePlaceholder.en
                    }
                  />
                </label>
                <button type="submit">
                  <BilingualLabel copy={goalCopy.create} />
                </button>
              </form>
            </article>

            <article className="surface-card">
              <div className="surface-card-header">
                <div>
                  <span className="surface-eyebrow">
                    <BilingualLabel copy={goalCopy.browse} compact />
                  </span>
                  <h3>
                    <BilingualLabel copy={goalCopy.existing} />
                  </h3>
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
                <p className="surface-help">
                  {goalCopy.noGoals.zh} · {goalCopy.noGoals.en}
                </p>
              )}
              <details className="advanced-lookup">
                <summary>
                  <BilingualLabel copy={goalCopy.advancedLookup} compact />
                </summary>
                <form className="inline-form" onSubmit={inspectGoal}>
                  <input
                    aria-label={bilingualAria(goalCopy.goalId)}
                    value={goalId}
                    onChange={(event) => setGoalId(event.target.value)}
                    placeholder="goal_..."
                  />
                  <button type="submit">
                    <BilingualLabel copy={goalCopy.open} compact />
                  </button>
                </form>
              </details>
            </article>
          </div>

          {goalError ? <div className="error-banner">{goalError}</div> : null}

          {goal ? (
            <article className="entity-sheet">
              <div className="entity-sheet-header">
                <div>
                  <span className="surface-eyebrow">
                    <BilingualLabel copy={goalCopy.selected} compact />
                  </span>
                  <h3>{goal.title}</h3>
                  <p>{goal.acceptance_criteria}</p>
                </div>
                <code className="entity-id">{goal.goal_id}</code>
              </div>

              <div className="entity-section">
                <div className="section-heading">
                  <div>
                    <span className="surface-eyebrow">
                      <BilingualLabel copy={goalCopy.execution} compact />
                    </span>
                    <h4>
                      <BilingualLabel copy={goalCopy.boundTasks} />
                    </h4>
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
                      </li>
                    ))}
                  </ul>
                ) : (
                  <div className="empty-state compact">
                    <strong>
                      {goalCopy.noTasks.zh} · {goalCopy.noTasks.en}
                    </strong>
                    <span>
                      {goalCopy.noTasksDescription.zh}
                      <span className="copy-en-line">
                        {goalCopy.noTasksDescription.en}
                      </span>
                    </span>
                  </div>
                )}
              </div>
            </article>
          ) : (
            <div className="empty-state">
              <span className="empty-state-mark">G</span>
              <strong>
                {goalCopy.noSelected.zh} · {goalCopy.noSelected.en}
              </strong>
              <p>{goalCopy.noSelectedDescription.zh}</p>
              <span>{goalCopy.noSelectedDescription.en}</span>
            </div>
          )}
        </div>
      ) : null}

      {activeView === "tasks" ? (
        <div className="workspace-stack workspace-tasks">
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
                  <small>
                    {taskCopy.runtimeOwnsProvisioning.zh} ·{" "}
                    {taskCopy.runtimeOwnsProvisioning.en}
                  </small>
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

                {knownWorktrees.length || knownWorktreeError ? (
                  <label>
                    <span>
                      <BilingualLabel copy={taskCopy.knownWorkspaces} compact />
                    </span>
                    <select
                      aria-label={bilingualAria(taskCopy.knownWorkspaces)}
                      value={
                        knownWorktrees.some(
                          (item) => item.locator === provisionWorktree,
                        )
                          ? provisionWorktree
                          : ""
                      }
                      onChange={(event) => {
                        if (event.target.value) {
                          setProvisionWorktree(event.target.value);
                        }
                      }}
                    >
                      <option value="">
                        {taskCopy.selectKnownWorkspace.zh} /{" "}
                        {taskCopy.selectKnownWorkspace.en}
                      </option>
                      {knownWorktrees.map((item) => (
                        <option
                          disabled={!!item.active_task_id}
                          key={item.resource_id}
                          value={item.locator}
                        >
                          {item.locator}
                          {item.active_task_id
                            ? " · " +
                              taskCopy.workspaceInUse.zh +
                              " / " +
                              taskCopy.workspaceInUse.en
                            : ""}
                        </option>
                      ))}
                    </select>
                    <small className="form-help">
                      {knownWorktreeError
                        ? knownWorktreeError
                        : taskCopy.workspaceManualHint.zh +
                          " · " +
                          taskCopy.workspaceManualHint.en}
                    </small>
                  </label>
                ) : null}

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
                          ? agentName(activeAgents[0].agent_id) +
                            " · " +
                            taskCopy.active.zh +
                            " / " +
                            taskCopy.active.en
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
                  <div className="provision-warning agent-recovery-card">
                    <strong>
                      <BilingualLabel copy={taskCopy.agentRecoveryTitle} />
                    </strong>
                    <span>
                      {agentRecoveryPlan.kind === "bootstrap"
                        ? taskCopy.agentRecoveryBootstrap.zh +
                          " · " +
                          taskCopy.agentRecoveryBootstrap.en
                        : taskCopy.agentRecoveryExisting.zh +
                          " · " +
                          taskCopy.agentRecoveryExisting.en}
                    </span>

                    {agentRecoveryPlan.kind === "existing" ? (
                      recoveryNeedsSelection ? (
                        <label>
                          <span>
                            <BilingualLabel
                              copy={taskCopy.agentRecoverySelect}
                              compact
                            />
                          </span>
                          <select
                            aria-label={bilingualAria(taskCopy.agentRecoverySelect)}
                            value={recoveryAgentId}
                            onChange={(event) =>
                              setRecoveryAgentId(event.target.value)
                            }
                          >
                            <option value="">
                              {taskCopy.agentRecoverySelectPlaceholder.zh} /{" "}
                              {taskCopy.agentRecoverySelectPlaceholder.en}
                            </option>
                            {recoveryCandidates.map((candidate) => (
                              <option
                                key={candidate.agentId}
                                value={candidate.agentId}
                              >
                                {agentName(candidate.agentId)} · {candidate.state}
                              </option>
                            ))}
                          </select>
                        </label>
                      ) : recoveryCandidates[0] ? (
                        <code>
                          {agentName(recoveryCandidates[0].agentId)} ·{" "}
                          {recoveryCandidates[0].state}
                        </code>
                      ) : null
                    ) : null}

                    <button
                      className="agent-recovery-action"
                      type="button"
                      disabled={!recoveryReady || isRecoveringAgent}
                      onClick={() => void recoverRunnableAgent()}
                    >
                      <BilingualLabel
                        copy={
                          isRecoveringAgent
                            ? taskCopy.agentRecovering
                            : agentRecoveryPlan.kind === "bootstrap"
                              ? taskCopy.agentRecoveryCreate
                              : taskCopy.agentRecoveryRestore
                        }
                      />
                    </button>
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
                        {item.goal_id
                          ? " · " + taskCopy.goalBound.zh + " / " + taskCopy.goalBound.en
                          : " · " + taskCopy.unbound.zh + " / " + taskCopy.unbound.en}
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
                  aria-label={bilingualAria(taskCopy.taskId)}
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
                  <button
                    type="button"
                    disabled={runRequestTaskIds.includes(task.task_id)}
                    onClick={() => void runTask()}
                  >
                    <BilingualLabel copy={taskCopy.run} />
                  </button>
                  <button
                    className="button-secondary button-caution"
                    type="button"
                    disabled={runRequestTaskIds.includes(task.task_id)}
                    onClick={() => void abandonTask()}
                  >
                    <BilingualLabel copy={taskCopy.abandon} />
                  </button>
                </div>
              ) : task.state === "running" ? (
                <div className="task-action-row">
                  <button
                    className="button-secondary button-caution"
                    type="button"
                    disabled={cancelRequestTaskIds.includes(task.task_id)}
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
                      aria-label={bilingualAria(taskCopy.recoveryEvidence)}
                      value={reconcileReason}
                      onChange={(event) => setReconcileReason(event.target.value)}
                      placeholder={
                        taskCopy.recoveryReasonPlaceholder.zh +
                        " / " +
                        taskCopy.recoveryReasonPlaceholder.en
                      }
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

              <div className="task-outcome-grid">
                <section className="task-outcome-card">
                  <div className="task-outcome-heading">
                    <span className="surface-eyebrow">
                      <BilingualLabel copy={taskCopy.outcomeKicker} compact />
                    </span>
                    <h4>
                      <BilingualLabel copy={taskCopy.outcomeTitle} />
                    </h4>
                  </div>
                  {task.result ? (
                    <div className="task-outcome-json">
                      <JsonBlock value={task.result} />
                    </div>
                  ) : (
                    <p className="task-outcome-empty">
                      {taskCopy.noResult.zh}
                      <span>{taskCopy.noResult.en}</span>
                    </p>
                  )}
                </section>

                <section className="task-outcome-card">
                  <div className="task-outcome-heading">
                    <span className="surface-eyebrow">
                      <BilingualLabel copy={taskCopy.outcomeKicker} compact />
                    </span>
                    <h4>
                      <BilingualLabel copy={taskCopy.feedbackTitle} />
                    </h4>
                  </div>
                  {taskFeedbackError ? (
                    <div className="task-outcome-error">{taskFeedbackError}</div>
                  ) : taskFeedback.length ? (
                    <ol className="task-feedback-list">
                      {taskFeedback.map((item) => (
                        <li key={item.feedback_id}>
                          <div className="task-feedback-heading">
                            <span>
                              {taskCopy.feedbackSequence.zh} /{" "}
                              {taskCopy.feedbackSequence.en} {item.sequence}
                            </span>
                            <time>{item.created_at}</time>
                          </div>
                          <p>{item.message}</p>
                          {Object.keys(item.payload).length ? (
                            <div className="task-feedback-payload">
                              <JsonBlock value={item.payload} />
                            </div>
                          ) : null}
                        </li>
                      ))}
                    </ol>
                  ) : (
                    <p className="task-outcome-empty">
                      {taskCopy.noFeedback.zh}
                      <span>{taskCopy.noFeedback.en}</span>
                    </p>
                  )}
                </section>

                <section className="task-outcome-card task-evidence-card">
                  <div className="task-outcome-heading">
                    <span className="surface-eyebrow">
                      <BilingualLabel copy={taskCopy.evidence} compact />
                    </span>
                    <h4>
                      <BilingualLabel copy={taskCopy.evidenceTitle} />
                    </h4>
                  </div>
                  <p className="task-evidence-description">
                    {taskCopy.evidenceDescription.zh}
                    <span>{taskCopy.evidenceDescription.en}</span>
                  </p>
                  {taskEvidenceError ? (
                    <div className="task-outcome-error">{taskEvidenceError}</div>
                  ) : taskEvidence ? (
                    <div className="task-evidence-content">
                      <div className="task-evidence-summary">
                        <strong>{taskEvidenceExplanation(taskEvidence).zh}</strong>
                        <span>{taskEvidenceExplanation(taskEvidence).en}</span>
                      </div>
                      <div className="task-evidence-meta">
                        <code>{taskEvidence.kind}</code>
                        <code>{taskEvidence.source}</code>
                        <time>{taskEvidence.observed_at}</time>
                      </div>
                      {Object.keys(taskEvidence.value).length ? (
                        <div className="task-evidence-json">
                          <JsonBlock value={taskEvidence.value} />
                        </div>
                      ) : null}
                    </div>
                  ) : (
                    <p className="task-outcome-empty">
                      {taskCopy.noEvidenceDetails.zh}
                      <span>{taskCopy.noEvidenceDetails.en}</span>
                    </p>
                  )}
                </section>
              </div>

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
              <p>{taskCopy.noTaskSelectedDescription.zh}</p>
              <span>{taskCopy.noTaskSelectedDescription.en}</span>
            </div>
          )}
        </div>
      ) : null}

      {activeView === "artifacts" ? (
        <div className="workspace-stack workspace-artifacts">
          <div className="workspace-heading">
            <div>
              <p className="workspace-kicker">
                <BilingualLabel copy={artifactCopy.kicker} compact />
              </p>
              <h2>
                <BilingualLabel copy={artifactCopy.heading} />
              </h2>
              <p>
                {artifactCopy.description.zh}
                <span className="copy-en-line">{artifactCopy.description.en}</span>
              </p>
            </div>
          </div>

          <div className="workspace-grid two-up">
            <article className="surface-card">
              <div className="surface-card-header">
                <div>
                  <span className="surface-eyebrow">
                    <BilingualLabel copy={artifactCopy.register} compact />
                  </span>
                  <h3>
                    <BilingualLabel copy={artifactCopy.newReference} />
                  </h3>
                </div>
              </div>
              <form className="stacked-form" onSubmit={createArtifact}>
                <label>
                  <span>
                    <BilingualLabel copy={artifactCopy.owningTask} compact />
                  </span>
                  <select
                    aria-label={bilingualAria(artifactCopy.owningTask)}
                    value={artifactTaskId}
                    onChange={(event) => setArtifactTaskId(event.target.value)}
                  >
                    <option value="">
                      {artifactCopy.selectTask.zh} / {artifactCopy.selectTask.en}
                    </option>
                    {tasks.map((item) => (
                      <option key={item.task_id} value={item.task_id}>
                        {item.title} · {item.state}
                      </option>
                    ))}
                  </select>
                </label>
                <div className="form-row">
                  <label>
                    <span>
                      <BilingualLabel copy={artifactCopy.name} compact />
                    </span>
                    <input
                      aria-label={bilingualAria(artifactCopy.name)}
                      value={artifactName}
                      onChange={(event) => setArtifactName(event.target.value)}
                      placeholder="report.md"
                    />
                  </label>
                  <label>
                    <span>
                      <BilingualLabel copy={artifactCopy.kind} compact />
                    </span>
                    <input
                      aria-label={bilingualAria(artifactCopy.kind)}
                      value={artifactKind}
                      onChange={(event) => setArtifactKind(event.target.value)}
                      placeholder="file"
                    />
                  </label>
                </div>
                <label>
                  <span>
                    <BilingualLabel copy={artifactCopy.locator} compact />
                  </span>
                  <input
                    aria-label={bilingualAria(artifactCopy.locator)}
                    value={artifactLocator}
                    onChange={(event) => setArtifactLocator(event.target.value)}
                    placeholder="E:/worktree/report.md"
                  />
                </label>
                <button type="submit">
                  <BilingualLabel copy={artifactCopy.registerAction} />
                </button>
              </form>
            </article>

            <article className="surface-card">
              <div className="surface-card-header">
                <div>
                  <span className="surface-eyebrow">
                    <BilingualLabel copy={artifactCopy.browse} compact />
                  </span>
                  <h3>
                    <BilingualLabel copy={artifactCopy.references} />
                  </h3>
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
                <p className="surface-help">
                  {artifactCopy.noReferences.zh} · {artifactCopy.noReferences.en}
                </p>
              )}
              <form className="stacked-form separated-form" onSubmit={inspectTaskArtifacts}>
                <label>
                  <span>
                    <BilingualLabel copy={artifactCopy.showOutputs} compact />
                  </span>
                  <select
                    aria-label={bilingualAria(artifactCopy.showOutputs)}
                    value={artifactTaskId}
                    onChange={(event) => setArtifactTaskId(event.target.value)}
                  >
                    <option value="">
                      {artifactCopy.selectTask.zh} / {artifactCopy.selectTask.en}
                    </option>
                    {tasks.map((item) => (
                      <option key={item.task_id} value={item.task_id}>
                        {item.title} · {item.state}
                      </option>
                    ))}
                  </select>
                </label>
                <button className="button-secondary" type="submit">
                  <BilingualLabel copy={artifactCopy.loadTaskOutputs} />
                </button>
              </form>
              <details className="advanced-lookup">
                <summary>
                  <BilingualLabel copy={artifactCopy.advancedLookup} compact />
                </summary>
                <form className="inline-form" onSubmit={inspectArtifact}>
                  <input
                    aria-label={bilingualAria(artifactCopy.artifactId)}
                    value={artifactId}
                    onChange={(event) => setArtifactId(event.target.value)}
                    placeholder="artifact_..."
                  />
                  <button type="submit">
                    <BilingualLabel copy={artifactCopy.open} compact />
                  </button>
                </form>
              </details>
            </article>
          </div>

          {artifactError ? <div className="error-banner">{artifactError}</div> : null}

          {artifact ? (
            <article className="entity-sheet">
              <div className="entity-sheet-header">
                <div>
                  <span className="surface-eyebrow">
                    <BilingualLabel copy={artifactCopy.selected} compact />
                    <span className="copy-en-line">{artifact.kind}</span>
                  </span>
                  <h3>{artifact.name}</h3>
                  <p className="artifact-locator">{artifact.locator}</p>
                </div>
                <code className="entity-id">{artifact.artifact_id}</code>
              </div>
              <div className="metric-row">
                <span>
                  <BilingualLabel copy={artifactCopy.owningTask} compact />
                </span>
                <code>{artifact.task_id}</code>
              </div>
            </article>
          ) : null}

          <article className="surface-card">
            <div className="section-heading">
              <div>
                <span className="surface-eyebrow">
                  <BilingualLabel copy={artifactCopy.taskProjection} compact />
                </span>
                <h3>
                  <BilingualLabel copy={artifactCopy.references} />
                </h3>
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
                <strong>
                  {artifactCopy.noLoaded.zh} · {artifactCopy.noLoaded.en}
                </strong>
                <span>
                  {artifactCopy.noLoadedDescription.zh}
                  <span className="copy-en-line">
                    {artifactCopy.noLoadedDescription.en}
                  </span>
                </span>
              </div>
            )}
          </article>
        </div>
      ) : null}

      {activeView === "channels" ? (
        <div className="workspace-stack workspace-channels">
          <div className="workspace-heading">
            <div>
              <p className="workspace-kicker">
                <BilingualLabel copy={channelCopy.kicker} compact />
              </p>
              <h2>
                <BilingualLabel copy={channelCopy.heading} />
              </h2>
              <p>
                {channelCopy.description.zh}
                <span className="copy-en-line">{channelCopy.description.en}</span>
              </p>
            </div>
          </div>

          <div className="workspace-grid two-up">
            <article className="surface-card">
              <div className="surface-card-header">
                <div>
                  <span className="surface-eyebrow">
                    <BilingualLabel copy={channelCopy.topic} compact />
                  </span>
                  <h3>
                    <BilingualLabel copy={channelCopy.create} />
                  </h3>
                </div>
              </div>
              <form className="stacked-form" onSubmit={createTopic}>
                <label>
                  <span>
                    <BilingualLabel copy={channelCopy.name} compact />
                  </span>
                  <input
                    aria-label={bilingualAria(channelCopy.name)}
                    value={topicName}
                    onChange={(event) => setTopicName(event.target.value)}
                    placeholder="review.verdict"
                  />
                </label>
                <label>
                  <span>
                    <BilingualLabel copy={channelCopy.payloadSchema} compact />
                  </span>
                  <input
                    aria-label={bilingualAria(channelCopy.payloadSchema)}
                    value={payloadSchema}
                    onChange={(event) => setPayloadSchema(event.target.value)}
                    placeholder="review.verdict/v1"
                  />
                </label>
                <div className="form-row">
                  <label>
                    <span>
                      <BilingualLabel copy={channelCopy.reliability} compact />
                    </span>
                    <select
                      aria-label={bilingualAria(channelCopy.reliability)}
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
                    <span>
                      <BilingualLabel copy={channelCopy.durability} compact />
                    </span>
                    <select
                      aria-label={bilingualAria(channelCopy.durability)}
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
                    <span>
                      <BilingualLabel copy={channelCopy.history} compact />
                    </span>
                    <select
                      aria-label={bilingualAria(channelCopy.history)}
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
                    <span>
                      <BilingualLabel copy={channelCopy.depth} compact />
                    </span>
                    <input
                      aria-label={bilingualAria(channelCopy.depth)}
                      inputMode="numeric"
                      value={depth}
                      onChange={(event) => setDepth(event.target.value)}
                      placeholder="10"
                    />
                  </label>
                </div>
                <button type="submit">
                  <BilingualLabel copy={channelCopy.create} />
                </button>
              </form>
            </article>

            <article className="surface-card">
              <div className="surface-card-header">
                <div>
                  <span className="surface-eyebrow">
                    <BilingualLabel copy={channelCopy.browse} compact />
                  </span>
                  <h3>
                    <BilingualLabel copy={channelCopy.existing} />
                  </h3>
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
                <p className="surface-help">
                  {channelCopy.noChannels.zh} · {channelCopy.noChannels.en}
                </p>
              )}

              <details className="advanced-lookup">
                <summary>
                  <BilingualLabel copy={channelCopy.advancedLookup} compact />
                </summary>
                <form className="inline-form" onSubmit={inspectTopic}>
                  <input
                    aria-label={bilingualAria(channelCopy.topicId)}
                    value={topicId}
                    onChange={(event) => setTopicId(event.target.value)}
                    placeholder="topic_..."
                  />
                  <button type="submit">
                    <BilingualLabel copy={channelCopy.open} compact />
                  </button>
                </form>
              </details>

              <div className="split-actions">
                <form className="stacked-form" onSubmit={subscribeTopic}>
                  <label>
                    <span>
                      <BilingualLabel copy={channelCopy.subscriberAgent} compact />
                    </span>
                    <select
                      aria-label={bilingualAria(channelCopy.subscriberAgent)}
                      value={subscriberAgentId}
                      onChange={(event) => setSubscriberAgentId(event.target.value)}
                    >
                      <option value="">
                        {channelCopy.selectAgent.zh} / {channelCopy.selectAgent.en}
                      </option>
                      {agents.map((item) => (
                        <option key={item.agent_id} value={item.agent_id}>
                          {item.name} · {item.state}
                        </option>
                      ))}
                    </select>
                  </label>
                  <button className="button-secondary" type="submit">
                    <BilingualLabel copy={channelCopy.subscribe} />
                  </button>
                </form>
                <form className="stacked-form" onSubmit={publishTopic}>
                  <label>
                    <span>
                      <BilingualLabel copy={channelCopy.publishPayload} compact />
                    </span>
                    <input
                      aria-label={bilingualAria(channelCopy.publishPayload)}
                      value={publishPayload}
                      onChange={(event) => setPublishPayload(event.target.value)}
                      placeholder='{"value":1}'
                    />
                  </label>
                  <button type="submit">
                    <BilingualLabel copy={channelCopy.publish} />
                  </button>
                </form>
              </div>
            </article>
          </div>

          {topicError ? <div className="error-banner">{topicError}</div> : null}

          {topic ? (
            <article className="entity-sheet">
              <div className="entity-sheet-header">
                <div>
                  <span className="surface-eyebrow">
                    <BilingualLabel copy={channelCopy.selected} compact />
                  </span>
                  <h3>{topic.name}</h3>
                  <code>{topic.topic_id}</code>
                </div>
                <span className="status-pill neutral">{topic.policy.reliability}</span>
              </div>
              <div className="workspace-grid three-up">
                <div className="fact-card">
                  <span>
                    <BilingualLabel copy={channelCopy.durability} compact />
                  </span>
                  <strong>{topic.policy.durability}</strong>
                </div>
                <div className="fact-card">
                  <span>
                    <BilingualLabel copy={channelCopy.history} compact />
                  </span>
                  <strong>{topic.policy.history}</strong>
                </div>
                <div className="fact-card">
                  <span>
                    <BilingualLabel copy={channelCopy.deadline} compact />
                  </span>
                  <strong>
                    <BilingualLabel
                      compact
                      copy={deadline?.missed ? channelCopy.missed : channelCopy.healthy}
                    />
                  </strong>
                </div>
              </div>

              <div className="workspace-grid two-up entity-section">
                <div>
                  <div className="section-heading">
                    <div>
                      <span className="surface-eyebrow">
                        <BilingualLabel copy={channelCopy.routing} compact />
                      </span>
                      <h4>
                        <BilingualLabel copy={channelCopy.subscriptions} />
                      </h4>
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
                            <BilingualLabel copy={channelCopy.remove} compact />
                          </button>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="surface-help">
                      {channelCopy.noSubscribers.zh} · {channelCopy.noSubscribers.en}
                    </p>
                  )}
                </div>
                <div>
                  <div className="section-heading">
                    <div>
                      <span className="surface-eyebrow">
                        <BilingualLabel copy={channelCopy.retention} compact />
                      </span>
                      <h4>
                        <BilingualLabel copy={channelCopy.messages} />
                      </h4>
                    </div>
                    <span className="count-badge">{retained.length}</span>
                  </div>
                  <p className="surface-help">
                    {channelCopy.retainedDescription.zh}
                    <span className="copy-en-line">
                      {channelCopy.retainedDescription.en}
                    </span>
                  </p>
                </div>
              </div>
            </article>
          ) : null}

          <article className="surface-card">
            <div className="surface-card-header">
              <div>
                <span className="surface-eyebrow">
                  <BilingualLabel copy={channelCopy.reliableDelivery} compact />
                </span>
                <h3>
                  <BilingualLabel copy={channelCopy.pendingDeliveries} />
                </h3>
              </div>
              <span className="count-badge">{pendingDeliveries.length}</span>
            </div>
            <form className="inline-form" onSubmit={loadPending}>
              <select
                aria-label={bilingualAria(channelCopy.subscriberAgentId)}
                value={pendingAgentId}
                onChange={(event) => setPendingAgentId(event.target.value)}
              >
                <option value="">
                  {channelCopy.selectAgent.zh} / {channelCopy.selectAgent.en}
                </option>
                {agents.map((item) => (
                  <option key={item.agent_id} value={item.agent_id}>
                    {item.name} · {item.state}
                  </option>
                ))}
              </select>
              <button className="button-secondary" type="submit">
                <BilingualLabel copy={channelCopy.load} compact />
              </button>
            </form>
            {deliveryError ? <div className="error-banner">{deliveryError}</div> : null}
            {pendingDeliveries.length ? (
              <ul className="entity-list">
                {pendingDeliveries.map((delivery) => (
                  <li key={delivery.delivery_id}>
                    <div>
                      <code>{delivery.delivery_id}</code>
                      <small>消息 / message · {delivery.message_id}</small>
                    </div>
                    <button
                      className="text-button"
                      type="button"
                      onClick={() => void acknowledgeDelivery(delivery.delivery_id)}
                    >
                      <BilingualLabel copy={channelCopy.acknowledge} compact />
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="surface-help">
                {channelCopy.noPending.zh} · {channelCopy.noPending.en}
              </p>
            )}
          </article>
        </div>
      ) : null}

      {activeView === "events" ? (
        <div className="workspace-stack workspace-events">
          <div className="workspace-heading">
            <div>
              <p className="workspace-kicker">
                <BilingualLabel copy={eventCopy.kicker} compact />
              </p>
              <h2>
                <BilingualLabel copy={eventCopy.heading} />
              </h2>
              <p>
                {eventCopy.description.zh}
                <span className="copy-en-line">{eventCopy.description.en}</span>
              </p>
            </div>
          </div>

          <article className="surface-card compact-card">
            <form className="lookup-bar" onSubmit={loadEvents}>
              <div>
                <span className="surface-eyebrow">
                  <BilingualLabel copy={eventCopy.aggregateFilter} compact />
                </span>
                <input
                  aria-label={bilingualAria(eventCopy.aggregateFilter)}
                  value={aggregateId}
                  onChange={(event) => setAggregateId(event.target.value)}
                  placeholder={
                    eventCopy.optionalAggregate.zh + " / " + eventCopy.optionalAggregate.en
                  }
                />
              </div>
              <button type="submit">
                <BilingualLabel copy={eventCopy.load} />
              </button>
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
              <strong>
                {eventCopy.noEvents.zh} · {eventCopy.noEvents.en}
              </strong>
              <p>{eventCopy.noEventsDescription.zh}</p>
              <span>{eventCopy.noEventsDescription.en}</span>
            </div>
          )}
        </div>
      ) : null}
    </MissionShell>
  );
}
