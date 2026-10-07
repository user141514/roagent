export type RuntimeReconnectSelection =
  | { kind: "goal"; id: string }
  | { kind: "artifact"; id: string }
  | { kind: "task-artifacts"; id: string }
  | { kind: "channel"; id: string }
  | null;

export function sameRuntimeReconnectSelection(
  left: RuntimeReconnectSelection,
  right: RuntimeReconnectSelection,
): boolean {
  if (left === null || right === null) {
    return left === right;
  }
  return left.kind === right.kind && left.id === right.id;
}

export function createRuntimeInventoryRefreshCoordinator() {
  let generation = 0;

  return {
    begin(): number {
      generation += 1;
      return generation;
    },
    canCommit(
      ticket: number,
      shouldCommit: () => boolean = () => true,
    ): boolean {
      return ticket === generation && shouldCommit();
    },
  };
}

export type RuntimeSelectedProjectionRehydrationOptions = {
  capturedSelection: RuntimeReconnectSelection;
  currentSelection: () => RuntimeReconnectSelection;
  refresh: (
    selection: Exclude<RuntimeReconnectSelection, null>,
    shouldCommit: () => boolean,
  ) => Promise<boolean>;
  shouldContinue: () => boolean;
};

export async function rehydrateSelectedRuntimeProjection(
  options: RuntimeSelectedProjectionRehydrationOptions,
): Promise<boolean> {
  const captured = options.capturedSelection;
  if (
    captured === null ||
    !options.shouldContinue() ||
    !sameRuntimeReconnectSelection(captured, options.currentSelection())
  ) {
    return false;
  }

  const shouldCommit = () =>
    options.shouldContinue() &&
    sameRuntimeReconnectSelection(captured, options.currentSelection());

  return await options.refresh(captured, shouldCommit);
}

export type RuntimeProjectionRefreshOptions = {
  refreshInventory: () => Promise<boolean>;
  refreshSelected: () => Promise<void>;
  shouldContinue: () => boolean;
};

export async function refreshRuntimeProjectionOnce(
  options: RuntimeProjectionRefreshOptions,
): Promise<boolean> {
  if (!options.shouldContinue()) {
    return false;
  }

  const inventoryRefreshed = await options.refreshInventory();
  if (!inventoryRefreshed || !options.shouldContinue()) {
    return false;
  }

  await options.refreshSelected();
  return options.shouldContinue();
}

export type RuntimeInventoryRehydrationOptions = {
  refresh: () => Promise<boolean>;
  shouldContinue: () => boolean;
  wait?: (milliseconds: number) => Promise<void>;
  retryDelayMs?: number;
  maxAttempts?: number;
};

const defaultWait = async (milliseconds: number) => {
  await new Promise<void>((resolve) => {
    globalThis.setTimeout(resolve, milliseconds);
  });
};

export async function rehydrateRuntimeInventory(
  options: RuntimeInventoryRehydrationOptions,
): Promise<boolean> {
  const wait = options.wait ?? defaultWait;
  const retryDelayMs = options.retryDelayMs ?? 250;
  const maxAttempts = options.maxAttempts ?? 3;

  for (let attempt = 0; attempt < maxAttempts; attempt += 1) {
    if (!options.shouldContinue()) {
      return false;
    }

    const success = await options.refresh();

    if (!options.shouldContinue()) {
      return false;
    }

    if (success) {
      return true;
    }

    if (attempt + 1 < maxAttempts) {
      await wait(retryDelayMs);
    }
  }

  return false;
}
