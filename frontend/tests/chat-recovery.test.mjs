import assert from "node:assert/strict";
import test from "node:test";
import { manualContinuationDraft } from "../src/chat-recovery.ts";

test("unknown partial output can create a reviewable continuation draft", () => {
  const draft = manualContinuationDraft({
    status: "unknown", text: "Explain the execution mechanism",
    reply: "Step one: confirm the model boundary.",
  });
  assert.ok(draft);
  assert.match(draft, /新请求，不是自动重试/);
  assert.match(draft, /Explain the execution mechanism/);
  assert.match(draft, /Step one: confirm the model boundary/);
  assert.match(draft, /请从已保存内容的结尾继续/);
});

test("no continuation for empty output or completed/failed turns", () => {
  for (const status of ["completed", "failed", "running", "queued", "cancelled"]) {
    assert.equal(manualContinuationDraft({ status, text: "text", reply: "output" }), null);
  }
  assert.equal(manualContinuationDraft({ status: "unknown", text: "text", reply: "   " }), null);
});

test("continuation draft stays below backend request bound and discloses truncation", () => {
  const draft = manualContinuationDraft({
    status: "unknown", text: "Q".repeat(9000),
    reply: "A".repeat(140000),
  });
  assert.ok(draft);
  assert.ok(draft.length < 12000);
  assert.match(draft, /原问题剩余部分省略/);
  assert.match(draft, /仅提供此前输出的最后 5000 个字符/);
});
