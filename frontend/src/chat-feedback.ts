/** Safe presentation from durable Chat receipts, never raw upstream exceptions. */
export function chatTurnFailure(
  provider: "codex" | "openai_api" | "omp_cli" | "omp_native" | "native_agent",
  status: string,
  errorCode: string | null,
): string {
  if (status === "unknown") {
    return "结果未得到模型终止确认，不会自动重发。请先检查当前 Provider 的连接状态，再决定是否手动重试。";
  }
  if (status !== "failed") return "";
  if (errorCode === "budget_exceeded") return "本轮达到执行预算，已有文字和工具证据已保留；不会自动追加请求。";
  if (provider === "native_agent") {
    if (errorCode === "authentication_failed") return "模型授权未通过；本机凭据存在不代表本次调用已获授权。";
    if (errorCode === "rate_limited") return "模型频率或额度限制；不会自动重发本轮任务。";
    if (errorCode === "network_unavailable") return "模型连接未成功，已完成的工具调用保留；请检查当前模型通道。";
    return "本轮原生执行未成功确认。请查看执行记录区分工具失败、模型失败和未确认结果。";
  }
  if (errorCode === "network_unavailable") {
    return provider === "codex"
      ? "Codex 模型服务连接失败，请检查 PC2 的 VPN/代理及 OpenAI 连接。"
      : provider === "omp_cli" || provider === "omp_native"
        ? "OMP 模型服务连接失败。已发现凭据不代表网络连接正常，请检查 OMP Provider 路由或代理。"
        : "API 服务连接失败，请检查所选 Base URL 和网络。";
  }
  if (errorCode === "authentication_failed") {
    return provider === "codex"
      ? "Codex 账户凭据或模型权限被拒绝，请重新检查本机登录。"
      : provider === "omp_native" || provider === "omp_cli"
        ? "OMP 模型凭据或权限被拒绝。已识别账户不代表模型调用已获授权。"
        : "API 凭据或模型权限被拒绝，请检查当前路由对应的 Key。";
  }
  if (errorCode === "rate_limited") return "模型服务达到频率或额度限制；请稍后再试。";
  if (errorCode === "empty_output") return "模型已结束但没有返回有效文字，不能计为完成。";
  if (errorCode === "provider_unavailable") {
    return "所选 Provider 尚未就绪，请检查本机 CLI、账号或模型配置。";
  }
  if (provider === "omp_native") {
    return "OMP Native 本轮请求没有成功确认。账户凭据可以被识别，但模型执行或协议仍可能失败；本轮不会自动重发。";
  }
  return "本轮模型请求失败；请检查 Provider 设置和连接。";
}
