// Electron Main: ein Controller, ein Fenster, opake Medien, keine freien Pfade.
// Der sandboxed Renderer spricht ausschliesslich ueber window.studio.* mit Main.
import {app,BrowserWindow,dialog,ipcMain,protocol,session} from 'electron';
import {readFile} from 'node:fs/promises';
import {readFileSync,readdirSync} from 'node:fs';
import {dirname,extname,join,resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import Ajv2020 from 'ajv/dist/2020.js';
import {RpcClient} from './lib/rpc_client.mjs';
import {createMediaRegistry} from './lib/media_registry.mjs';
import {createBridge,createProjectTokenStore,CHANNEL} from './bridge.mjs';
import {loadTools} from '../../../scripts/local-tools.mjs';

const here=dirname(fileURLToPath(import.meta.url));
const repoRoot=resolve(here,'../../..');
const engineDir=resolve(repoRoot,'engine');
const uiRoot=resolve(repoRoot,'apps/desktop/dist');
const UI_URL='app://studio/index.html';
const UI_HOST='studio';
const MEDIA_HOST='media';
const MAX_LINE=1024*1024;
const DIALECT='https://json-schema.org/draft/2020-12/schema';
const CANDIDATE_REF='foley.candidate.dto';
const CANDIDATE_REFS=new Set([CANDIDATE_REF,`#/$defs/${CANDIDATE_REF}`]);
// erlaubte UI-Assets: index.html sowie Vite-Ausgaben unter assets/<name>-<hash>.<ext>
const UI_ASSET_RE=/^(?:index\.html|assets\/[A-Za-z0-9_][A-Za-z0-9_.-]*-[A-Za-z0-9_-]{8,64}\.(?:js|css|svg|png|woff2))$/;
// RpcClient erhaelt nur einen minimalen Windows-Kontext ohne Secrets.
const SAFE_ENV_KEYS=['SystemRoot','windir','SystemDrive','TEMP','TMP','PATH','PATHEXT','ComSpec','USERPROFILE','HOMEDRIVE','HOMEPATH','APPDATA','LOCALAPPDATA'];
function safeChildEnv(){
  const out={};
  for(const k of SAFE_ENV_KEYS){const v=process.env[k];if(typeof v==='string'&&v.length>0)out[k]=v;}
  return out;
}
const MIME_BY_EXT=new Map([
  ['.html','text/html; charset=utf-8'],
  ['.js','text/javascript; charset=utf-8'],
  ['.css','text/css; charset=utf-8'],
  ['.svg','image/svg+xml'],
  ['.png','image/png'],
  ['.woff2','font/woff2'],
]);
const CSP=["default-src 'none'","script-src 'self'","style-src 'self' 'unsafe-inline'","img-src 'self' data:","font-src 'self'","media-src foley:","connect-src 'none'","frame-ancestors 'none'","base-uri 'none'","form-action 'none'","worker-src 'self' blob:"].join('; ');

protocol.registerSchemesAsPrivileged([
  {scheme:'app',privileges:{standard:true,secure:true,supportFetchAPI:true}},
  {scheme:'foley',privileges:{standard:true,secure:true,stream:true}},
]);

let win=null;
let client=null;
let bridge=null;
let shuttingDown=false;
let fatalCode=null;

function fatal(code){
  if(fatalCode)return;
  fatalCode=code;
  process.stderr.write(`MAIN_FATAL ${code}\n`);
  try{bridge?.freeze(code);}catch{/*ignore*/}
  void shutdown(1);
}

// --- Shared-DTO-Auflösung (nur foley.candidate.dto inline) -----------------

function cloneNode(node){
  if(Array.isArray(node))return node.map(cloneNode);
  if(node!==null&&typeof node==='object'){
    const out={};
    for(const [k,v] of Object.entries(node))if(k!=='$id')out[k]=cloneNode(v);
    return out;
  }
  return node;
}

function loadSharedCandidate(){
  const path=join(engineDir,'contracts','_shared','candidate.dto.json');
  let doc;
  try{doc=JSON.parse(readFileSync(path,'utf8'));}
  catch{throw new Error('CONTRACT_INVALID_JSON');}
  if(doc===null||typeof doc!=='object'||Array.isArray(doc))throw new Error('CONTRACT_INVALID_JSON');
  return doc;
}

function inlineCandidateRefs(doc,shared){
  const body=cloneNode(shared);
  if(!body.$schema)body.$schema=DIALECT;
  const copy=()=>cloneNode(body);
  const isCandidateRefNode=(node)=>{
    if(typeof node.$ref!=='string'||!CANDIDATE_REFS.has(node.$ref))return false;
    for(const k of Object.keys(node))if(k!=='$ref'&&k!=='$schema'&&k!=='$id')return false;
    return true;
  };
  const walk=(node)=>{
    if(Array.isArray(node))return node.map(walk);
    if(node!==null&&typeof node==='object'){
      if(isCandidateRefNode(node))return copy();
      const out={};
      for(const [k,v] of Object.entries(node))out[k]=walk(v);
      return out;
    }
    return node;
  };
  const stripIds=(node,top)=>{
    if(Array.isArray(node)){for(const v of node)stripIds(v,false);return;}
    if(node!==null&&typeof node==='object'){
      if(!top)delete node.$id;
      for(const v of Object.values(node))stripIds(v,false);
    }
  };
  for(const spec of Object.values(doc)){
    if(spec===null||typeof spec!=='object')continue;
    for(const label of ['params','result']){
      const schema=spec[label];
      if(schema===null||typeof schema!=='object')continue;
      const walked=walk(schema);
      if(!walked.$schema)walked.$schema=DIALECT;
      stripIds(walked,true);
      spec[label]=walked;
    }
  }
}

// Die shared-Datei emittiert eine top-level allOf-variante (candidates.detail);
// Ajv kompiliert beide ohne $id-Kollision, da stripIds innere $id entfernt.
function loadContract(contractPath){
  let doc;
  try{doc=JSON.parse(readFileSync(contractPath,'utf8'));}
  catch{throw new Error('CONTRACT_INVALID_JSON');}
  if(doc===null||typeof doc!=='object'||Array.isArray(doc))throw new Error('CONTRACT_NOT_OBJECT');
  for(const name of ['batch.json','requests.json','extras.json']){
    const p=join(dirname(contractPath),name);
    let extra;
    try{extra=JSON.parse(readFileSync(p,'utf8'));}
    catch(e){
      if(e&&typeof e==='object'&&e.code==='ENOENT')continue;
      throw new Error('CONTRACT_INVALID_JSON');
    }
    if(extra===null||typeof extra!=='object'||Array.isArray(extra))throw new Error('CONTRACT_NOT_OBJECT');
    for(const [k,v] of Object.entries(extra)){
      if(Object.prototype.hasOwnProperty.call(doc,k))throw new Error('CONTRACT_DUPLICATE_METHOD');
      doc[k]=v;
    }
  }
  const methods=Object.keys(doc).sort();
  if(methods.length===0)throw new Error('CONTRACT_EMPTY');
  for(const m of methods){
    const spec=doc[m];
    if(spec===null||typeof spec!=='object'||!spec.params||!spec.result)throw new Error('CONTRACT_BAD_METHOD');
  }
  inlineCandidateRefs(doc,loadSharedCandidate());
  return {methods,doc};
}

function buildValidators(contractDoc){
  const ajv=new Ajv2020({
    strict:true,allErrors:false,validateFormats:true,allowUnionTypes:true,strictRequired:false,
    coerceTypes:false,useDefaults:false,removeAdditional:false,
    validateSchema:true,discriminator:false,
  });
  ajv.addFormat('uuid',/^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$/);
  ajv.addFormat('date-time',(v)=>typeof v==='string'&&Number.isFinite(Date.parse(v))&&/[tT]/.test(v));
  const compiled=new Map();
  for(const [m,spec] of Object.entries(contractDoc)){
    for(const label of ['params','result']){
      const name=`${m}.${label}`;
      let fn;
      try{fn=ajv.compile(spec[label]);}
      catch(e){
        const reason=typeof e?.message==='string'?e.message.replace(/[\r\n]+/g,' ').slice(0,240):'unknown';
        process.stderr.write(`SCHEMA_COMPILE_FAIL ${name} ${reason}\n`);
        const err=new Error(`SCHEMA_COMPILE ${name}`);err.code='SCHEMA_COMPILE';throw err;
      }
      compiled.set(name,fn);
    }
  }
  return {check(name,value,label){
    const fn=compiled.get(name);
    if(!fn){const e=new Error('SCHEMA_VIOLATION');e.code='SCHEMA_VIOLATION';throw e;}
    if(fn(value))return;
    const first=(fn.errors&&fn.errors[0])||{instancePath:'',keyword:'invalid'};
    const e=new Error(`SCHEMA ${label} ${first.instancePath||'/'} ${first.keyword}`);
    e.code='SCHEMA_VIOLATION';e.validationPath=first.instancePath;e.keyword=first.keyword;
    throw e;
  }};
}

// --- Startup --------------------------------------------------------------

async function start(){
  const python=loadTools(repoRoot).get('python');
  if(!python)throw new Error('MISSING_PYTHON');

  const contract=loadContract(join(engineDir,'contracts','rpc.json'));
  const validators=buildValidators(contract.doc);
  if(!contract.methods.includes('shutdown'))throw new Error('SHUTDOWN_METHOD_MISSING');

  // Kein Kind-Env: Tools laufen mit geerbtem Minimal-Kontext, nie Secrets.
  client=new RpcClient({
    executable:python,
    args:['-B','-X','utf8','-m','foley_engine','controller','--stdio'],
    cwd:engineDir,
    methods:contract.methods,
    maxLine:MAX_LINE,
    env:safeChildEnv(),
  });

  const hello=await client.call('hello',{protocol_version:1},60000);
  validators.check('hello.result',hello,'hello.result');
  if(hello.protocol_version!==1)throw new Error('PROTOCOL_MISMATCH');

  bridge=createBridge({
    client,
    tokens:createProjectTokenStore(),
    compiled:contract.doc,
    createRegistry:(root)=>createMediaRegistry({root}),
    validateParams:(method,params)=>validators.check(`${method}.params`,params,`${method}.params`),
    validateResult:(method,result)=>validators.check(`${method}.result`,result,`${method}.result`),
    dialogs:{
      show:(view,opts)=>win?dialog.showOpenDialog(win,opts):Promise.resolve({canceled:true,filePaths:[]}),
      save:(opts)=>win?dialog.showSaveDialog(win,opts):Promise.resolve({canceled:true,filePath:''}),
      message:(opts)=>win?dialog.showMessageBox(win,opts):Promise.resolve({response:0,checkboxChecked:false}),
    },
  });

  const ses=session.fromPartition('persist:studio');
  ses.setPermissionRequestHandler((_wc,_p,cb)=>cb(false));
  ses.setPermissionCheckHandler(()=>false);
  ses.setDevicePermissionHandler(()=>false);
  ses.setSpellCheckerEnabled(false);

  ses.protocol.handle('app',async(req)=>{
    if(req.method!=='GET')return new Response(null,{status:405,headers:{Allow:'GET'}});
    let url;
    try{url=new URL(req.url);}catch{return new Response(null,{status:404});}
    if(url.protocol!=='app:'||url.host!==UI_HOST)return new Response(null,{status:404});
    const name=url.pathname.replace(/^\//,'');
    if(!UI_ASSET_RE.test(name))return new Response(null,{status:404});
    let body;
    try{body=await readFile(join(uiRoot,name));}catch{return new Response(null,{status:404});}
    const mime=MIME_BY_EXT.get(extname(name).toLowerCase())||'application/octet-stream';
    return new Response(body,{headers:{
      'Content-Type':mime,
      'Content-Security-Policy':CSP,
      'X-Content-Type-Options':'nosniff',
      'Cache-Control':'no-store',
      'Cross-Origin-Resource-Policy':'same-origin',
    }});
  });
  ses.protocol.handle('foley',req=>{
    if(req.url.startsWith(`foley://${MEDIA_HOST}/asset/`))return bridge.handleMedia(req);
    return new Response(null,{status:404});
  });

  win=new BrowserWindow({width:1280,height:840,show:false,backgroundColor:'#111315',webPreferences:{
    session:ses,
    preload:resolve(repoRoot,'apps/desktop/preload/index.cjs'),
    sandbox:true,contextIsolation:true,nodeIntegration:false,webSecurity:true,webviewTag:false,
    allowRunningInsecureContent:false,spellcheck:false,
  }});
  const wc=win.webContents;
  wc.setWindowOpenHandler(()=>({action:'deny'}));
  wc.on('will-navigate',(e)=>e.preventDefault());
  wc.on('will-redirect',(e)=>e.preventDefault());
  const blockRendererGone=()=>{
    if(shuttingDown)return;
    try{bridge?.resetRenderer();}catch{/*ignore*/}
    // Kein Reload-Loop: nach Renderercrash nur autoritativer Reset.
    win?.webContents.stop();
  };
  wc.on('render-process-gone',()=>{blockRendererGone();win?.reload();});
  wc.on('did-start-navigation',(_e,_url,isInPlace,isMainFrame)=>{if(isMainFrame&&!isInPlace){try{bridge?.resetRenderer();}catch{/*ignore*/}}});
  wc.on('unresponsive',()=>{try{win?.webContents.stop();}catch{/*ignore*/}});

  ses.webRequest.onBeforeRequest((details,callback)=>{
    const url=details.url;
    if(url.startsWith('app://')||url.startsWith('foley://')||url.startsWith('devtools://'))return callback({cancel:false});
    return callback({cancel:true});
  });

  ipcMain.handle(CHANNEL,async(event,payload)=>{
    if(!win||event.sender!==wc||event.senderFrame!==wc.mainFrame)return {ok:false,code:'UNTRUSTED_SENDER'};
    if(event.senderFrame?.url!==UI_URL)return {ok:false,code:'UNTRUSTED_ORIGIN'};
    if(fatalCode)return {ok:false,code:fatalCode};
    try{return {ok:true,value:await bridge.dispatch(payload)};}
    catch(e){
      const code=typeof e?.code==='string'&&/^[A-Z0-9_]{1,80}$/.test(e.code)?e.code:'INTERNAL_ERROR';
      return {ok:false,code};
    }
  });

  win.once('ready-to-show',()=>win?.show());
  await win.loadURL(UI_URL);
}

async function shutdown(exitCode=0){
  if(shuttingDown)return;
  shuttingDown=true;
  try{ipcMain.removeHandler(CHANNEL);}catch{/*ignore*/}
  try{bridge?.close();}catch{/*ignore*/}
  if(client){
    try{
      await Promise.race([client.call('shutdown',{},4000),new Promise(r=>setTimeout(r,4500))]);
    }catch{/* Schon geschlossen oder Timeout.*/}
    try{await client.close(3000);}catch{exitCode=exitCode||1;}
  }
  app.exit(exitCode);
}

app.on('web-contents-created',(_e,contents)=>{contents.on('will-attach-webview',(e)=>e.preventDefault());});
app.on('window-all-closed',()=>{if(!shuttingDown)void shutdown(0);});
app.on('before-quit',(e)=>{if(shuttingDown)return;e.preventDefault();void shutdown(0);});

app.whenReady().then(start).catch((err)=>{
  const raw=typeof err?.code==='string'?err.code:(typeof err?.message==='string'?err.message:'');
  const code=typeof raw==='string'&&/^[A-Z0-9_]{1,60}$/.test(raw)?raw:'STARTUP_FAILED';
  process.stderr.write(`STARTUP_ERROR ${code}\n`);
  fatal(code);
});

process.on('uncaughtException',()=>fatal('MAIN_CRASH'));
process.on('unhandledRejection',()=>fatal('MAIN_REJECTION'));
