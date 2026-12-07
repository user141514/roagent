import test from "node:test";
import assert from "node:assert/strict";
import {recommendedProtocol,protocolMismatch} from "../src/api-route-protocol.ts";

test("DeepSeek Anthropic URL auto-selects the only compatible protocol",()=>{
  assert.equal(recommendedProtocol("https://api.deepseek.com/anthropic","responses"),"anthropic_messages");
  assert.equal(recommendedProtocol("https://api.deepseek.com/anthropic/v1","chat_completions"),"anthropic_messages");
  assert.match(protocolMismatch("https://api.deepseek.com/anthropic","responses"),/Anthropic/);
});
test("DeepSeek OpenAI-style root supports Responses or ChatCompletions, not Anthropic",()=>{
  assert.equal(recommendedProtocol("https://api.deepseek.com","anthropic_messages"),"responses");
  assert.equal(recommendedProtocol("https://api.deepseek.com","chat_completions"),"chat_completions");
  assert.equal(protocolMismatch("https://api.deepseek.com","responses"),null);
});
test("Unrecognized custom routes remain user-controlled, without heuristic credential changes",()=>{
  assert.equal(recommendedProtocol("https://custom.example/v1","anthropic_messages"),"anthropic_messages");
  assert.equal(protocolMismatch("https://custom.example/v1","responses"),null);
  assert.equal(recommendedProtocol("garbled","chat_completions"),"chat_completions");
});
