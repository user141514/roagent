export type RecoveryAgentState = "created" | "configured";

export type RecoveryStep = "configure" | "activate";

export type AgentRecoveryCandidate = {
  agentId: string;
  state: RecoveryAgentState;
  steps: RecoveryStep[];
};

export type AgentRecoveryPlan =
  | { kind: "none" }
  | { kind: "existing"; candidates: AgentRecoveryCandidate[] }
  | { kind: "bootstrap" };

export type AgentLike = {
  agent_id: string;
  state: string;
};

export function createAgentInventoryRefreshCoordinator<
  T extends AgentLike,
>() {
  let generation = 0;

  return async function refreshAgentInventory(
    fetchAgents: () => Promise<T[]>,
    commitAgents: (agents: T[]) => void,
    setFresh: (fresh: boolean) => void,
    shouldCommit: () => boolean = () => true,
  ): Promise<boolean> {
    const requestGeneration = ++generation;
    setFresh(false);

    try {
      const agents = await fetchAgents();
      if (
        requestGeneration !== generation ||
        !shouldCommit()
      ) {
        return false;
      }

      commitAgents(agents);
      setFresh(true);
      return true;
    } catch (error) {
      if (requestGeneration === generation && shouldCommit()) {
        setFresh(false);
      }
      throw error;
    }
  };
}

export class AgentRecoverySelectionError extends Error {
  constructor() {
    super("agent recovery selection required");
  }
}

export type AgentRecoveryOperations = {
  createAgent: () => Promise<string>;
  configureAgent: (agentId: string) => Promise<void>;
  activateAgent: (agentId: string) => Promise<void>;
  refreshAgents: () => Promise<void>;
};

export async function executeAgentRecovery(
  plan: AgentRecoveryPlan,
  selectedAgentId: string,
  operations: AgentRecoveryOperations,
): Promise<string | null> {
  let recoveredAgentId = "";

  try {
    if (plan.kind === "none") {
      return null;
    }

    if (plan.kind === "bootstrap") {
      recoveredAgentId = await operations.createAgent();
      await operations.configureAgent(recoveredAgentId);
    } else {
      const selectedId =
        plan.candidates.length === 1
          ? plan.candidates[0].agentId
          : selectedAgentId.trim();
      const candidate = plan.candidates.find(
        (item) => item.agentId === selectedId,
      );
      if (!candidate) {
        throw new AgentRecoverySelectionError();
      }

      recoveredAgentId = candidate.agentId;
      if (candidate.steps.includes("configure")) {
        await operations.configureAgent(recoveredAgentId);
      }
    }

    await operations.activateAgent(recoveredAgentId);
    return recoveredAgentId;
  } finally {
    await operations.refreshAgents();
  }
}

export function planAgentRecovery(agents: AgentLike[]): AgentRecoveryPlan {
  if (agents.length === 0 || agents.some((agent) => agent.state === "active")) {
    return { kind: "none" };
  }

  const candidates = agents.flatMap<AgentRecoveryCandidate>((agent) => {
    if (agent.state === "created") {
      return [
        {
          agentId: agent.agent_id,
          state: "created",
          steps: ["configure", "activate"],
        },
      ];
    }
    if (agent.state === "configured") {
      return [
        {
          agentId: agent.agent_id,
          state: "configured",
          steps: ["activate"],
        },
      ];
    }
    return [];
  });

  if (candidates.length > 0) {
    return { kind: "existing", candidates };
  }

  return { kind: "bootstrap" };
}
