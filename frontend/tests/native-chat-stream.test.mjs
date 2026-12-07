import test from 'node:test';
import assert from 'node:assert/strict';
import { applyChatEvent, preferChatSnapshot, decodeSseFrames, followChatEvents } from '../src/native-chat-stream.ts';

const empty = () => ({conversation:{id:'c'},turns:[],event_cursor:0,activity:[]});
const event = (seq, kind, text='', data=null) => ({seq,kind,text,data,conversation_id:'c',turn_id:'t',created_at:'2026-10-17T00:00:00Z'});

test('stream merges a real turn, deltas, tool evidence and terminal outcome without duplicate text', () => {
  let state = applyChatEvent(empty(),event(1,'user','inspect drives',{request_id:'r',execution_scope:'local_storage'}));
  state = applyChatEvent(state,event(2,'running'));
  state = applyChatEvent(state,event(3,'delta','磁盘'));
  const once = state;
  assert.equal(applyChatEvent(state,event(3,'delta','磁盘')),once);
  state = applyChatEvent(state,event(6,'tool.completed','',{agent_id:'main',call_id:'tool1',name:'list_drives',result:{ok:true}}));
  state = applyChatEvent(state,event(7,'completed','',{error_code:null}));
  assert.equal(state.turns[0].reply,'磁盘');
  assert.equal(state.turns[0].status,'completed');
  assert.equal(state.activity.filter(e=>e.kind==='tool.completed').length,1);
  assert.equal(state.event_cursor,7); // global SQLite sequence can have gaps from other conversations
  assert.equal(applyChatEvent(state,{...event(9,'delta','wrong'),conversation_id:'other'}),state);
});

test('a delayed snapshot cannot roll back streamed text or terminal state',()=>{
  const newer = {...empty(),event_cursor:12};
  assert.equal(preferChatSnapshot(newer,{...empty(),event_cursor:5}),newer);
  const fresh={...empty(),event_cursor:13};
  assert.equal(preferChatSnapshot(newer,fresh),fresh);
});

test('SSE frames preserve UTF-8 JSON, CRLF, comments and partial boundaries',()=>{
  const first=decodeSseFrames(': heartbeat\r\n\r\nid: 2\r\nevent: chat\r\ndata: '+JSON.stringify(event(2,'delta','你好'))+'\r\n\r\nid: 3\n');
  assert.equal(first.events.length,1);
  assert.equal(first.events[0].text,'你好');
  assert.equal(first.rest,'id: 3\n');
  assert.throws(()=>decodeSseFrames('x'.repeat(600000)),/large/);
});

test('disconnect reconnects only with persisted cursor, never POST or resend',async()=>{
  const stop=new AbortController();
  const calls=[]; const got=[];
  const fetcher=async (url,options)=>{
    calls.push({url,method:options.method,headers:options.headers});
    const seq=calls.length===1?8:9;
    const body='id: '+seq+'\nevent: chat\ndata: '+JSON.stringify(event(seq,'delta','x'))+'\n\n';
    return new Response(body,{headers:{'Content-Type':'text/event-stream'}});
  };
  await followChatEvents({conversationId:'c',token:'local-only',after:7,signal:stop.signal,fetcher,
    reconnectDelay:1,onEvent:e=>{got.push(e.seq);if(e.seq===9)stop.abort();},onStatus:()=>{}});
  assert.deepEqual(got,[8,9]);
  assert.match(calls[0].url,/after=7/);assert.match(calls[1].url,/after=8/);
  assert.ok(calls.every(c=>c.method==='GET'&&!c.url.includes('local-only')));
});
