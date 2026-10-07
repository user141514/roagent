export type RuntimeHealthState = "ready" | "unavailable" | "checking";

export function runtimeHealthState(value: unknown): RuntimeHealthState {
  if (!value || typeof value !== "object" || !("ready" in value)) {
    return "checking";
  }
  return (value as { ready?: unknown }).ready === true
    ? "ready"
    : "unavailable";
}

export class RuntimeHealthTimeoutError extends Error {
  constructor(message = "timed out waiting for Runtime health") {
    super(message);
    this.name = "RuntimeHealthTimeoutError";
  }
}

export type RuntimeHealthMonitorOptions<T> = {
  fetchHealth: (signal: AbortSignal) => Promise<T>;
  onReady: (health: T) => void;
  onUnavailable: (error: Error) => void;
  shouldContinue: () => boolean;
  wait?: (milliseconds: number) => Promise<void>;
  pollIntervalMs?: number;
  requestTimeoutMs?: number;
};

const defaultWait = async (milliseconds: number) => {
  await new Promise<void>((resolve) => {
    globalThis.setTimeout(resolve, milliseconds);
  });
};

type HealthOutcome<T> =
  | { kind: "ready"; value: T }
  | { kind: "error"; error: unknown }
  | { kind: "timeout" };

export async function monitorRuntimeHealth<T>(
  options: RuntimeHealthMonitorOptions<T>,
): Promise<void> {
  const wait = options.wait ?? defaultWait;
  const pollIntervalMs = options.pollIntervalMs ?? 2500;
  const requestTimeoutMs = options.requestTimeoutMs ?? 1500;

  while (options.shouldContinue()) {
    const controller = new AbortController();
    let timedOut = false;
    let timeoutId: ReturnType<typeof globalThis.setTimeout> | undefined;

    const timeoutPromise = new Promise<HealthOutcome<T>>((resolve) => {
      timeoutId = globalThis.setTimeout(() => {
        timedOut = true;
        resolve({ kind: "timeout" });
        controller.abort();
      }, requestTimeoutMs);
    });

    const fetchPromise = Promise.resolve()
      .then(() => options.fetchHealth(controller.signal))
      .then<HealthOutcome<T>, HealthOutcome<T>>(
        (value) => ({ kind: "ready", value }),
        (error: unknown) =>
          timedOut ? { kind: "timeout" } : { kind: "error", error },
      );

    const outcome = await Promise.race([fetchPromise, timeoutPromise]);
    if (timeoutId !== undefined) {
      globalThis.clearTimeout(timeoutId);
    }

    if (!options.shouldContinue()) {
      return;
    }

    if (outcome.kind === "ready") {
      options.onReady(outcome.value);
    } else if (outcome.kind === "timeout") {
      options.onUnavailable(new RuntimeHealthTimeoutError());
    } else {
      const error =
        outcome.error instanceof Error
          ? outcome.error
          : new Error(String(outcome.error));
      options.onUnavailable(error);
    }

    if (!options.shouldContinue()) {
      return;
    }
    await wait(pollIntervalMs);
  }
}
