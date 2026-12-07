import test from 'node:test';
import assert from 'node:assert/strict';
import {EventEmitter} from 'node:events';
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import {fileURLToPath} from 'node:url';

const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
async function host(){
  const app=new EventEmitter();let resolveReady;let stopCount=0;const errors=[];const windows=[];
  app.setName=()=>{};app.setPath=()=>{};app.getPath=()=>'/tmp/unused';
  app.requestSingleInstanceLock=()=>true;
  app.whenReady=()=>new Promise(resolve=>{resolveReady=resolve;});
  app.quit=()=>{};
  class Window extends EventEmitter{
    constructor(){super();this.dead=false;this.focused=0;this.restored=0;this.shown=0;windows.push(this);
      this.webContents=new EventEmitter();this.webContents.setWindowOpenHandler=()=>{};
      this.webContents.session={setPermissionRequestHandler(){},setPermissionCheckHandler(){}};
      this.webContents.isDestroyed=()=>this.dead;this.webContents.openDevTools=()=>{this.assertLive();};}
    assertLive(){if(this.dead)throw TypeError('Object has been destroyed');}
    isDestroyed(){return this.dead;}
    isMinimized(){this.assertLive();return true;}
    restore(){this.assertLive();this.restored++;}
    focus(){this.assertLive();this.focused++;}
    show(){this.assertLive();this.shown++;}
    getBounds(){this.assertLive();return {width:1000,height:800};}
    setTitle(){this.assertLive();}
    async loadURL(){}
    destroy(){this.dead=true;this.emit('closed');}
  }
  const modules={electron:{app,BrowserWindow:Window,dialog:{showErrorBox:(...a)=>errors.push(a)},shell:{openExternal:async()=>{}},session:{}},
    'node:fs':{...fs,readFileSync(){throw Error('No stored bounds');}},'node:path':path,
    './runtime-service.cjs':{startOwnedRuntime:async()=>({backendOrigin:'http://127.0.0.1:5000',child:{}}),stopOwnedRuntime:async()=>{stopCount++;}},
    './frontend-server.cjs':{startFrontendServer:async()=>({origin:'http://127.0.0.1:5001',close:async()=>{}})}};
  const source=fs.readFileSync(path.join(root,'desktop','main.cjs'),'utf8');
  vm.runInNewContext(source,{require:name=>{if(!(name in modules))throw Error('Unexpected '+name);return modules[name];},
    __dirname:path.join(root,'desktop'),process:{env:{},argv:[]},console,setTimeout,clearTimeout,URL},{filename:'main.cjs'});
  resolveReady();await new Promise(r=>setImmediate(r));await new Promise(r=>setImmediate(r));
  return {app,windows,errors,get stopCount(){return stopCount;}};
}

test('second instance after a window was destroyed never calls Electron native methods',async()=>{
  const h=await host();assert.equal(h.windows.length,1);const w=h.windows[0];
  w.destroy();
  assert.doesNotThrow(()=>h.app.emit('second-instance'));
  assert.equal(w.focused,0);
  assert.deepEqual(h.errors,[]);
});
test('second instance still focuses the existing live window',async()=>{
  const h=await host();h.app.emit('second-instance');
  assert.equal(h.windows.length,1);assert.equal(h.windows[0].focused,1);assert.equal(h.windows[0].restored,1);
});
test('late ready-to-show after closing is ignored',async()=>{
  const h=await host();const w=h.windows[0];w.destroy();
  assert.doesNotThrow(()=>w.emit('ready-to-show'));
  assert.equal(w.shown,0);
});
test('second launch during shutdown neither revives nor refocuses a closing window',async()=>{
  const h=await host();h.app.emit('before-quit',{preventDefault(){}});
  assert.doesNotThrow(()=>h.app.emit('second-instance'));
  assert.equal(h.windows[0].focused,0);
  await new Promise(r=>setImmediate(r));assert.equal(h.stopCount,1);
});
