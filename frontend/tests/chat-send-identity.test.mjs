import test from "node:test";
import assert from "node:assert/strict";
import {
  chatSendScope, pendingChatSend, draftAfterAcceptedSend,
} from "../src/chat-send-identity.ts";

test("same exact Chat message + conversation reuses idempotent IDs after lost acknowledgment",()=>{
  let number=0;
  const key=()=>String(++number);
  const scope=chatSendScope("codex","E:\\roagent",null,"gpt-5.6-luna");
  const first=pendingChatSend(null,scope,"  hello  ",key);
  const retry=pendingChatSend(first,scope,"hello",key);
  assert.strictEqual(retry,first);
  assert.equal(number,2);
  const next=pendingChatSend(first,scope,"hello again",key);
  assert.notEqual(next.turnRequestId,first.turnRequestId);
  assert.notEqual(next.createRequestId,first.createRequestId);
});

test("changing provider, model, conversation, or worktree gives a new send intent",()=>{
  let n=0;
  const key=()=>"id"+(++n);
  const base=chatSendScope("codex","E:/roagent",null,"gpt-5.6-luna");
  const first=pendingChatSend(null,base,"Hello",key);
  for(const scope of [
    chatSendScope("openai_api","E:/roagent",null,"gpt-5.6-luna"),
    chatSendScope("codex","E:/roagent",null,"gpt-6-sol"),
    chatSendScope("codex","E:/roagent","conv_a","gpt-5.6-luna"),
    chatSendScope("codex","E:/different",null,"gpt-5.6-luna"),
  ]){
    assert.notEqual(pendingChatSend(first,scope,"Hello",key).turnRequestId,
      first.turnRequestId);
  }
  assert.equal(chatSendScope("codex","E:\\roagent",null,"gpt-5.6-luna"),
    base);
});

test("acceptance of original send does not wipe newer draft typed during request",()=>{
  assert.equal(draftAfterAcceptedSend("Hello","Hello"),"");
  assert.equal(draftAfterAcceptedSend("Hello again","Hello"),"Hello again");
});
