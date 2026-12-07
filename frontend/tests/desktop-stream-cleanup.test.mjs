import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);
const {startFrontendServer}=require('../desktop/frontend-server.cjs');

test('closing a frontend SSE subscription closes only its upstream observation connection',async()=>{
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'roagent-proxy-test-'));fs.writeFileSync(path.join(dir,'index.html'),'test');
  let closed=false;let response;let upstreamSocket;
  const upstream=http.createServer((_req,res)=>{response=res;upstreamSocket=res.socket;
    res.writeHead(200,{'content-type':'text/event-stream'});res.write(': ready\n\n');
    res.on('close',()=>{closed=true;});});
  await new Promise(r=>upstream.listen(0,'127.0.0.1',r));
  const ui=await startFrontendServer({dist:dir,backendOrigin:'http://127.0.0.1:'+upstream.address().port});
  const request=http.get(ui.origin+'/studio/chat/conversations/c/stream');
  request.on('error',()=>{});
  try{
    await new Promise((resolve,reject)=>{request.once('response',res=>{res.once('data',()=>{request.destroy();resolve();});});request.once('error',reject);});
    await new Promise(r=>setTimeout(r,120));
    assert.equal(closed,true,'orphaned SSE upstream remains active after renderer is gone');
  }finally{
    request.destroy();response?.destroy();upstreamSocket?.destroy();
    await ui.close();await new Promise(r=>upstream.close(r));fs.rmSync(dir,{recursive:true,force:true});
  }
});
