/** Durable Chat events, independent of model requests. Reconnecting never sends a prompt. */
export type ChatEvent = {
  seq: number; conversation_id: string; turn_id: string; kind: string;
  text: string; created_at: string; data?: Record<string, unknown> | null;
};
export type StreamTurn = {
  id: string; text: string; reply: string; status: string; error_code: string | null;
  created_at: string; updated_at?: string; request_id?: string; execution_scope?: string;
  allow_delegation?: boolean; model_id?: string | null;
};
export type StreamHistory = {
  conversation: {id: string}; turns: StreamTurn[];
  event_cursor?: number; activity?: ChatEvent[];
};
export type StreamStatus = 'connecting' | 'connected' | 'reconnecting' | 'unauthorized';
const terminal = new Set(['completed','failed','unknown','cancelled']);

export function preferChatSnapshot<T extends StreamHistory>(current: T | null, snapshot: T): T {
  return current?.conversation.id === snapshot.conversation.id &&
    (current.event_cursor ?? 0) > (snapshot.event_cursor ?? 0) ? current : snapshot;
}

export function applyChatEvent<T extends StreamHistory>(history: T, event: ChatEvent): T {
  if (event.conversation_id !== history.conversation.id || event.seq <= (history.event_cursor ?? 0)) return history;
  let turns = history.turns;
  const idx = turns.findIndex(t=>t.id===event.turn_id);
  if (event.kind === 'user' && idx < 0) {
    turns = [...turns, {id:event.turn_id,text:event.text,reply:'',status:'queued',error_code:null,
      created_at:event.created_at,updated_at:event.created_at,
      request_id:typeof event.data?.request_id==='string'?event.data.request_id:undefined,
      execution_scope:typeof event.data?.execution_scope==='string'?event.data.execution_scope:undefined,
      allow_delegation:event.data?.allow_delegation===true,
      model_id:typeof event.data?.model_id==='string'?event.data.model_id:null}];
  } else if (idx >= 0) {
    const old=turns[idx]; let next=old;
    if (event.kind==='delta' && !terminal.has(old.status)) {
      next={...old,reply:old.reply+event.text,updated_at:event.created_at};
    } else if (['running','cancelling',...terminal].includes(event.kind) && !terminal.has(old.status)) {
      next={...old,status:event.kind,updated_at:event.created_at,
        error_code:typeof event.data?.error_code==='string'?event.data.error_code:null};
    }
    if(next!==old) turns=turns.map((t,i)=>i===idx?next:t);
  }
  const activity=event.data && event.kind!=='agent.delta'
    ? [...(history.activity??[]),event].slice(-1000) : history.activity;
  return {...history,turns,event_cursor:event.seq,activity};
}

export function decodeSseFrames(buffer: string): {events:ChatEvent[];rest:string} {
  if(buffer.length>524288) throw Error('SSE frame too large');
  const normalized=buffer.replace(/\r\n/g,'\n');
  const events:ChatEvent[]=[];let start=0;let end:number;
  while((end=normalized.indexOf('\n\n',start))>=0){
    const block=normalized.slice(start,end);start=end+2;
    let id='';let name='';const payload:string[]=[];
    for(const line of block.split('\n')){
      if(line.startsWith('id:'))id=line.slice(3).trim();
      if(line.startsWith('event:'))name=line.slice(6).trim();
      if(line.startsWith('data:'))payload.push(line.slice(5).replace(/^ /,''));
    }
    if(name!=='chat'||!payload.length)continue;
    const row=JSON.parse(payload.join('\n')) as ChatEvent;
    if(!Number.isSafeInteger(row.seq)||row.seq<1||String(row.seq)!==id||
       typeof row.conversation_id!=='string'||typeof row.turn_id!=='string'||
       typeof row.kind!=='string'||typeof row.text!=='string'||typeof row.created_at!=='string'){
      throw Error('Invalid Chat event');
    }
    events.push(row);
  }
  return {events,rest:normalized.slice(start)};
}

async function pause(ms:number,signal:AbortSignal):Promise<void>{
  if(signal.aborted)return;
  await new Promise<void>(resolve=>{
    const done=()=>{clearTimeout(timer);signal.removeEventListener('abort',done);resolve();};
    const timer=setTimeout(done,ms);signal.addEventListener('abort',done,{once:true});
  });
}

export async function followChatEvents({conversationId,token,after,signal,onEvent,onStatus,
  fetcher=fetch,reconnectDelay=500}: {
    conversationId:string;token:string;after:number;signal:AbortSignal;
    onEvent:(event:ChatEvent)=>void;onStatus:(status:StreamStatus)=>void;
    fetcher?:typeof fetch;reconnectDelay?:number;
}):Promise<void>{
  let cursor=after;let failures=0;
  while(!signal.aborted){
    const attempt=new AbortController();
    const abort=()=>attempt.abort();signal.addEventListener('abort',abort,{once:true});
    let idle:ReturnType<typeof setTimeout>|undefined;
    const renew=()=>{clearTimeout(idle);idle=setTimeout(()=>attempt.abort(),20000);};
    let reader:ReadableStreamDefaultReader<Uint8Array>|undefined;
    try{
      onStatus(failures?'reconnecting':'connecting');renew();
      const response=await fetcher('/studio/chat/conversations/'+encodeURIComponent(conversationId)+
        '/stream?after='+cursor,{method:'GET',signal:attempt.signal,cache:'no-store',
          headers:{Accept:'text/event-stream','X-RoAgent-Terminal-Key':token}});
      if(response.status===401||response.status===403){onStatus('unauthorized');return;}
      if(!response.ok||!response.headers.get('Content-Type')?.includes('text/event-stream')||!response.body){
        throw Error('Chat event stream unavailable');
      }
      onStatus('connected');reader=response.body.getReader();const decoder=new TextDecoder();let buffer='';
      while(!signal.aborted){
        const part=await reader.read();if(part.done)break;
        renew();buffer+=decoder.decode(part.value,{stream:true});
        const decoded=decodeSseFrames(buffer);buffer=decoded.rest;
        for(const event of decoded.events){
          if(signal.aborted)break;
          if(event.conversation_id!==conversationId)throw Error('Conversation identity mismatch');
          if(event.seq<=cursor)continue;
          onEvent(event);cursor=event.seq;failures=0;
        }
      }
      if(!signal.aborted)onStatus('reconnecting');
    }catch{
      if(!signal.aborted)onStatus('reconnecting');
    }finally{
      clearTimeout(idle);attempt.abort();signal.removeEventListener('abort',abort);
      if(reader){try{await reader.cancel();}catch{/* Closed by abort. */}}
    }
    failures++;
    await pause(Math.min(5000,reconnectDelay*2**Math.min(failures-1,4)),signal);
  }
}
