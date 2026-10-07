export type ObservableTask = {
  task_id: string;
  state: string;
};

export type TaskRunObservationResult<T extends ObservableTask> = {
  task: T;
  requestError: unknown | null;
};

export function shouldSurfaceRunRequestError(
  authoritativeState: string,
  requestError: unknown | null,
): boolean {
  if (requestError === null || requestError === undefined) {
    return false;
  }

  return !new Set(["failed", "succeeded", "cancelled", "cancelling"]).has(
    authoritativeState,
  );
}

export class TaskObservationTimeoutError extends Error {
  constructor(message = "timed out waiting for authoritative Task observation") {
    super(message);
    this.name = "TaskObservationTimeoutError";
  }
}

export function createTaskOperationLock() {
  const activeTaskIds = new Set<string>();

  return {
    acquire(taskId: string): boolean {
      if (activeTaskIds.has(taskId)) {
        return false;
      }
      activeTaskIds.add(taskId);
      return true;
    },
    release(taskId: string): void {
      activeTaskIds.delete(taskId);
    },
    snapshot(): string[] {
      return [...activeTaskIds];
    },
  };
}

export function createTaskSnapshotCoordinator<T extends ObservableTask>() {
  let sequence = 0;
  const latestTicketByTask = new Map<string, number>();

  function nextTicket(): number {
    sequence += 1;
    return sequence;
  }

  return {
    invalidate(taskId: string): number {
      const ticket = nextTicket();
      latestTicketByTask.set(taskId, ticket);
      return ticket;
    },

    async observe(
      taskId: string,
      fetchTask: () => Promise<T>,
      commitTask: (task: T) => void,
      shouldCommit: () => boolean = () => true,
    ): Promise<{ task: T; committed: boolean }> {
      const ticket = nextTicket();
      latestTicketByTask.set(taskId, ticket);
      const task = await fetchTask();

      if (
        latestTicketByTask.get(taskId) !== ticket ||
        !shouldCommit()
      ) {
        return { task, committed: false };
      }

      commitTask(task);
      return { task, committed: true };
    },

    commitAuthoritative(task: T, commitTask: (task: T) => void): number {
      const ticket = nextTicket();
      latestTicketByTask.set(task.task_id, ticket);
      commitTask(task);
      return ticket;
    },

    beginInventory(): number {
      return nextTicket();
    },

    mergeInventory(ticket: number, incoming: T[], current: T[]): T[] {
      const currentById = new Map(current.map((task) => [task.task_id, task]));
      const incomingIds = new Set<string>();
      const merged: T[] = [];

      for (const task of incoming) {
        incomingIds.add(task.task_id);
        const latestTicket = latestTicketByTask.get(task.task_id) ?? 0;

        if (latestTicket > ticket) {
          const currentTask = currentById.get(task.task_id);
          if (currentTask) {
            merged.push(currentTask);
          }
          continue;
        }

        latestTicketByTask.set(task.task_id, ticket);
        merged.push(task);
      }

      for (const task of current) {
        if (incomingIds.has(task.task_id)) {
          continue;
        }
        const latestTicket = latestTicketByTask.get(task.task_id) ?? 0;
        if (latestTicket > ticket) {
          merged.push(task);
        }
      }

      return merged;
    },
  };
}

export type SelectedTaskDetailTicket = {
  taskId: string;
  generation: number;
};

export function createSelectedTaskDetailGate() {
  let generation = 0;

  return {
    begin(taskId: string): SelectedTaskDetailTicket {
      generation += 1;
      return { taskId, generation };
    },
    invalidate(): void {
      generation += 1;
    },
    canCommit(ticket: SelectedTaskDetailTicket, selectedTaskId: string): boolean {
      return ticket.generation === generation && ticket.taskId === selectedTaskId;
    },
  };
}

export type TaskRunObservationOptions<T extends ObservableTask> = {
  startRun: () => Promise<void>;
  fetchTask: () => Promise<T>;
  commitTask: (task: T) => void;
  wait?: (milliseconds: number) => Promise<void>;
  pollIntervalMs?: number;
  maxStartupPolls?: number;
  observationTimeoutMs?: number;
};

const defaultWait = async (milliseconds: number) => {
  await new Promise<void>((resolve) => {
    globalThis.setTimeout(resolve, milliseconds);
  });
};

type ObservationOutcome<T> =
  | { kind: "snapshot"; task: T }
  | { kind: "error"; error: unknown }
  | { kind: "run-settled" }
  | { kind: "timeout" };

async function boundedFetch<T>(
  fetchTask: () => Promise<T>,
  timeoutMs: number,
): Promise<T> {
  const outcome = await Promise.race([
    Promise.resolve()
      .then(fetchTask)
      .then<ObservationOutcome<T>, ObservationOutcome<T>>(
        (task) => ({ kind: "snapshot", task }),
        (error: unknown) => ({ kind: "error", error }),
      ),
    defaultWait(timeoutMs).then<ObservationOutcome<T>>(() => ({
      kind: "timeout",
    })),
  ]);

  if (outcome.kind === "snapshot") {
    return outcome.task;
  }
  if (outcome.kind === "error") {
    throw outcome.error;
  }
  throw new TaskObservationTimeoutError();
}

export type TaskProjectionMonitorOptions<T extends ObservableTask> = {
  fetchTask: () => Promise<T>;
  onSnapshot: (task: T) => void;
  onTerminal: (task: T) => Promise<void> | void;
  onObservationError?: (error: Error) => void;
  shouldContinue: () => boolean;
  wait?: (milliseconds: number) => Promise<void>;
  pollIntervalMs?: number;
  observationTimeoutMs?: number;
};

export function isTerminalTaskState(state: string): boolean {
  return state === "succeeded" || state === "failed" || state === "cancelled";
}

export async function monitorTaskProjection<T extends ObservableTask>(
  options: TaskProjectionMonitorOptions<T>,
): Promise<void> {
  const wait = options.wait ?? defaultWait;
  const pollIntervalMs = options.pollIntervalMs ?? 1000;
  const observationTimeoutMs = options.observationTimeoutMs ?? 1500;

  while (options.shouldContinue()) {
    let snapshot: T;
    try {
      snapshot = await boundedFetch(options.fetchTask, observationTimeoutMs);
    } catch (error) {
      if (!options.shouldContinue()) {
        return;
      }
      const normalized =
        error instanceof Error ? error : new Error(String(error));
      options.onObservationError?.(normalized);
      await wait(pollIntervalMs);
      continue;
    }

    if (!options.shouldContinue()) {
      return;
    }

    options.onSnapshot(snapshot);

    if (isTerminalTaskState(snapshot.state)) {
      await options.onTerminal(snapshot);
      return;
    }

    if (!options.shouldContinue()) {
      return;
    }
    await wait(pollIntervalMs);
  }
}

export async function observeTaskRun<T extends ObservableTask>(
  options: TaskRunObservationOptions<T>,
): Promise<TaskRunObservationResult<T>> {
  const wait = options.wait ?? defaultWait;
  const pollIntervalMs = options.pollIntervalMs ?? 100;
  const maxStartupPolls = options.maxStartupPolls ?? 20;
  const observationTimeoutMs = options.observationTimeoutMs ?? 1500;

  let requestError: unknown | null = null;
  let requestSettled = false;

  const runPromise = Promise.resolve()
    .then(options.startRun)
    .catch((error: unknown) => {
      requestError = error;
    })
    .finally(() => {
      requestSettled = true;
    });

  for (let index = 0; index < maxStartupPolls && !requestSettled; index += 1) {
    const observationPromise = Promise.resolve()
      .then(options.fetchTask)
      .then<ObservationOutcome<T>, ObservationOutcome<T>>(
        (task) => ({ kind: "snapshot", task }),
        (error: unknown) => ({ kind: "error", error }),
      );

    const outcome = await Promise.race([
      observationPromise,
      runPromise.then<ObservationOutcome<T>>(() => ({ kind: "run-settled" })),
      defaultWait(observationTimeoutMs).then<ObservationOutcome<T>>(() => ({
        kind: "timeout",
      })),
    ]);

    if (outcome.kind === "run-settled") {
      break;
    }

    if (outcome.kind === "snapshot") {
      options.commitTask(outcome.task);
      if (outcome.task.state !== "pending") {
        break;
      }
    }

    if (!requestSettled) {
      await Promise.race([wait(pollIntervalMs), runPromise]);
    }
  }

  await runPromise;

  const finalTask = await boundedFetch(options.fetchTask, observationTimeoutMs);
  options.commitTask(finalTask);
  return { task: finalTask, requestError };
}
