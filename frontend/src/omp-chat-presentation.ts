/** Read-only user-facing interpretation of OMP Chat evidence.
 * Credential discovery and catalog membership are not successful inference.
 */
/** The frontend bundle and the live Python API may have different versions. */
export function ompBackendCompatibilityMessage(
  backendVersion: number | undefined,
  configLoaded: boolean,
): string | null {
  if (!configLoaded) return "正在检查 RoAgent 后端协议版本…";
  return backendVersion === 2
    ? null
    : "前后端版本不一致：请保存工作并重新启动 RoAgent";
}

export type OmpChatIndicator = Readonly<{
  tone: "unverified" | "observed" | "failed" | "uncertain" | "pending";
  label: string;
}>;

export function ompChatIndicator({
  reachable, credentialRecognized, modelListed, lastTurnStatus,
}: {
  reachable: boolean;
  credentialRecognized: boolean;
  modelListed: boolean;
  lastTurnStatus?: string | null;
}): OmpChatIndicator {
  // A persisted failure/unknown result is historical evidence. A later
  // credential refresh must never hide that outcome from the user.
  if (lastTurnStatus === "failed") return {
    tone: "failed", label: "上一次模型请求失败 · 请查看下方错误",
  };
  if (lastTurnStatus === "unknown") return {
    tone: "uncertain", label: "上一轮结果未确认 · 不会自动重发",
  };
  if (!reachable) return {
    tone: "unverified", label: "尚未连通 OMP 本机服务",
  };
  if (!credentialRecognized || !modelListed) return {
    tone: "unverified", label: "OMP 可连接，但所选模型或账户尚未确认",
  };
  if (lastTurnStatus === "completed") return {
    tone: "observed", label: "本对话上一轮推理已确认完成",
  };
  if (lastTurnStatus === "queued" || lastTurnStatus === "running" ||
      lastTurnStatus === "cancelling") return {
    tone: "pending", label: "请求执行中 · 等待模型确认",
  };
  return {
    tone: "unverified", label: "已发现账户凭据和模型 · 推理尚未验证",
  };
}
