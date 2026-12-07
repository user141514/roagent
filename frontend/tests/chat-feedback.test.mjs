import test from "node:test";
import assert from "node:assert/strict";
import {chatTurnFailure} from "../src/chat-feedback.ts";

test("an unknown outcome never invites automatic resend",()=>{
  const result=chatTurnFailure("codex","unknown","outcome_unknown");
  assert.match(result,/不会自动重发/);
  assert.match(result,/终止确认/);
});

test("network/auth errors name the correct selected Provider",()=>{
  assert.match(chatTurnFailure("codex","failed","network_unavailable"),/Codex/);
  assert.match(chatTurnFailure("openai_api","failed","network_unavailable"),/Base URL/);
  assert.match(chatTurnFailure("omp_cli","failed","network_unavailable"),/OMP/);
  assert.match(chatTurnFailure("codex","failed","authentication_failed"),/登录/);
});

test("failed or empty output is not falsely described as success",()=>{
  assert.match(chatTurnFailure("codex","failed","empty_output"),/不能计为完成/);
  assert.equal(chatTurnFailure("codex","completed",null),"");
});
