import test from "node:test";
import assert from "node:assert/strict";
import { ompBackendCompatibilityMessage, ompChatIndicator } from "../src/omp-chat-presentation.ts";

const discovered = { reachable: true, credentialRecognized: true, modelListed: true };

test("old running Python backend blocks OMP send until protocol is updated", () => {
  assert.match(ompBackendCompatibilityMessage(undefined, true), /版本不一致/);
  assert.match(ompBackendCompatibilityMessage(1, true), /版本不一致/);
  assert.equal(ompBackendCompatibilityMessage(2, true), null);
  assert.match(ompBackendCompatibilityMessage(undefined, false), /正在检查/);
});

test("credential and catalog discovery never claim successful inference", () => {
  assert.deepEqual(ompChatIndicator(discovered), {
    tone: "unverified",
    label: "已发现账户凭据和模型 · 推理尚未验证",
  });
});

test("a completed turn is the only route to green inference confirmation", () => {
  assert.equal(ompChatIndicator({ ...discovered, lastTurnStatus: "completed" }).tone, "observed");
  assert.equal(ompChatIndicator({ ...discovered, lastTurnStatus: "failed" }).tone, "failed");
  assert.equal(ompChatIndicator({ ...discovered, lastTurnStatus: "unknown" }).tone, "uncertain");
  assert.equal(ompChatIndicator({ ...discovered, lastTurnStatus: "running" }).tone, "pending");
});

test("missing provider authorization prevents fresh readiness claims", () => {
  const state = ompChatIndicator({
    reachable: false, credentialRecognized: true, modelListed: true,
    lastTurnStatus: "completed",
  });
  assert.equal(state.tone, "unverified");
  assert.match(state.label, /尚未连通/);
});

test("a durable failed or unknown turn remains visible during credential refresh", () => {
  assert.equal(ompChatIndicator({
    reachable: false, credentialRecognized: false, modelListed: false,
    lastTurnStatus: "failed",
  }).tone, "failed");
  assert.equal(ompChatIndicator({
    reachable: false, credentialRecognized: false, modelListed: false,
    lastTurnStatus: "unknown",
  }).tone, "uncertain");
});
