/* RoAgent's stateless model transport. No agent runtime, CLI, tools or session orchestration.
 * The Python owner supplies context, executes tool calls and persists all run events.
 * Credentials are resolved and consumed INSIDE this process through the installed SDK.
 */
import { createInterface } from "node:readline";
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const send = (frame: object) => process.stdout.write(JSON.stringify({roagent_model: 1, ...frame}) + "\n");
const safeCode = (status: unknown) => status === 401 || status === 403 ? "authentication_failed"
  : status === 429 ? "rate_limited" : status === 400 || status === 404 ? "model_unavailable"
  : "network_unavailable";

let phase = "bootstrap";
const category = (value: unknown) => {
  const text = String(value || "").toLowerCase();
  return text.includes("unauthorized") || text.includes("token") ? "authorization"
    : text.includes("schema") || text.includes("required") || text.includes("invalid") ? "request_contract"
    : text.includes("connection") || text.includes("fetch") || text.includes("timeout") ? "transport"
    : text.includes("not a function") || text.includes("undefined") ? "sdk_contract" : "unclassified";
};
async function main() {
  const root = process.argv[2];
  if (!root) throw new Error("sdk_missing");
  const lines = createInterface({input: process.stdin, crlfDelay: Infinity});
  const input = await new Promise<string>((resolve) => lines.once("line", resolve));
  lines.close();
  if (!input || input.length > 1500000) throw new Error("invalid_request");
  const request = JSON.parse(input);
  const controller = new AbortController();
  const deadline = setTimeout(() => controller.abort(), request.op === "catalog" ? 25000 : 175000);
  process.once("SIGTERM", () => controller.abort());
  try {
    const [{discoverAuthStorage}, {ModelRegistry}, {streamSimple}] = await Promise.all([
      import(pathToFileURL(join(root, "src/sdk.ts")).href),
      import(pathToFileURL(join(root, "src/config/model-registry.ts")).href),
      import(pathToFileURL(join(root, "node_modules/@oh-my-pi/pi-ai/src/index.ts")).href),
    ]);
    const auth = await discoverAuthStorage(undefined, {cwd: process.cwd()});
    const registry = new ModelRegistry(auth);
    await registry.refresh();
    if (request.op === "catalog") {
      const packageInfo = JSON.parse(await readFile(join(root, "package.json"), "utf8"));
      const models = registry.getAvailable().filter((m: any) => m.input?.includes("text"));
      send({type: "catalog", sdkVersion: packageInfo.version, models: models.slice(0, 150).map((m: any) => ({
        provider: m.provider, id: m.id, name: m.name || m.id, reasoning: !!m.reasoning,
      }))});
      return;
    }
    if (request.op !== "generate" || !Array.isArray(request.messages) || !Array.isArray(request.tools)) {
      throw new Error("invalid_request");
    }
    const model = registry.find(request.provider, request.model);
    if (!model || !registry.hasConfiguredAuth(model)) {
      send({type: "error", code: "model_unavailable"});
      return;
    }
    phase = "auth";
    const apiKey = await registry.getApiKey(model, request.session_id, {signal: controller.signal});
    if (!apiKey) {
      send({type: "error", code: "authentication_failed"});
      return;
    }
    phase = "stream";
    send({type: "accepted", provider: model.provider, model: model.id});
    const stream = streamSimple(model, {
      systemPrompt: request.system,
      messages: request.messages.map((message: any) => message.role === "assistant" ? {
        api: model.api, provider: model.provider, model: model.id, stopReason: "stop",
        usage: {input: 0, output: 0, cacheRead: 0, cacheWrite: 0, totalTokens: 0,
          cost: {input: 0, output: 0, cacheRead: 0, cacheWrite: 0, total: 0}},
        ...message,
      } : message),
      tools: request.tools,
    }, {
      apiKey, signal: controller.signal, reasoning: "medium",
      maxTokens: 4096, sessionId: request.session_id,
      streamFirstEventTimeoutMs: 120000, streamIdleTimeoutMs: 120000,
      codexSseMaxAttempts: 1, maxRetryDelayMs: 1, acceptEmptyResponse: true,
      providerRetryWait: async () => { throw new Error("roagent_no_automatic_replay"); },
    });
    for await (const event of stream) {
      if (event.type === "text_delta") send({type: "delta", delta: event.delta});
      else if (event.type === "toolcall_start") send({type: "activity", activity: "preparing_tool"});
      // Hidden reasoning stays within the SDK context, never in visible activity.
    }
    const message = await stream.result();
    if (message.stopReason === "error" || message.stopReason === "aborted") {
      send({type: "error", code: safeCode(message.httpStatus), status: message.httpStatus ?? null,
        phase, category: category(message.errorMessage)});
      return;
    }
    send({type: "result", message});
  } finally {
    clearTimeout(deadline);
  }
}

try {
  await main();
} catch (error: any) {
  const allowed = new Set(["sdk_missing", "invalid_request"]);
  send({type: "error", code: allowed.has(error?.message) ? error.message
    : error instanceof TypeError ? "sdk_contract_mismatch" : safeCode(error?.status),
    phase, category: category(error?.message), status: error?.status ?? null});
} finally {
  // SDK metadata watchers are not an execution lifetime owner.
  process.exit(0);
}
