// Main-process bridge: capability tokens, dialogs, schema-gated controller calls, media.
// No backdoors; tests inject fakes by constructing createBridge directly.
import {stat,readdir,realpath} from 'node:fs/promises';
import {randomBytes} from 'node:crypto';
import {isAbsolute,resolve,basename,sep} from 'node:path';
import {unified} from 'unified';
import remarkParse from 'remark-parse';
import remarkGfm from 'remark-gfm';
import {extractRequests} from './lib/request_ast.mjs';
import {importWindows} from './lib/import_windows.mjs';

export const CHANNEL='studio:call';

const CREATE_ONLY_METHODS=new Set(['project.create']);
const OPEN_METHODS=new Set(['project.open']);
const MUTATING_METHODS=new Set([
  'project.create','project.open','project.close','project.backup',
  'import.commit','request.parse','request.commit','request.assign','request.bulk_assign',
  'naming.apply','batch.create','batch.start','batch.pause','batch.resume','batch.cancel','batch.retry',
  'editor.commit','editor.save_draft','editor.reset','proposal.adopt','proposal.dismiss',
  'review.set','review.bulk','review.undo','loop.render','separator.run','separator.cancel',
  'export.prepare','export.start','export.recover','export.verify','settings.set','recovery.reconcile',
  'review.action',
]);
const READONLY_METHODS=new Set([
  'hello','doctor','get_state',
  'import.preview','naming.preview',
  'batch.summary','jobs.list','batch.status','batch.list','calibration.status','candidates.list','candidates.detail','proposal.list',
  'media.peaks','editor.get_draft','loop.propose','separator.status',
  'export.preview','export.status','provenance.get','settings.get','keymap.validate',
  'recovery.inspect','tracks.list','request.parse','request.list',
]);
const EXPORT_TARGET_METHODS=new Set(['export.preview','export.prepare','export.start','export.recover','export.verify','export.status']);
const ALLOWED_METHODS=new Set([...CREATE_ONLY_METHODS,...OPEN_METHODS,...MUTATING_METHODS,...READONLY_METHODS]);
const DIALOG_KINDS=new Set(['create','open','files','folder','target']);
const DROP_MAX=500;
const MARKDOWN_MAX_BYTES=900*1024;
// Import/Export verarbeiten viele Dateien und verifizieren jedes Artefakt.
// Die Grenze ist bewusst endlich, aber groß genug für 500er-Auswahlen.
const LONG_CALL_TIMEOUT_MS=15*60*1000;
const LONG_CALL_METHODS=new Set([
  'import.preview','import.commit','export.preview','export.prepare','export.start',
  'export.recover','export.verify','project.backup','recovery.reconcile',
]);
const UTF8=new TextEncoder();
const TOKEN_HASH_RE=/^[a-f0-9]{64}$/;
// Public media URL bound to the registry reverse-proxy scheme (main/index.mjs).
const PUBLIC_MEDIA_PATH_RE=/^\/asset\/([a-f0-9]{64})$/;
const REGISTRY_MEDIA_RE=/^foley-media:\/\/asset\/([a-f0-9]{64})$/;
const FORBIDDEN_PARAM_KEYS=new Set(['path','root_path','target_path','files','root','paths','target']);
const MARKDOWN_METHODS=new Set(['request.parse','request.commit']);

function sepFor(){return process.platform==='win32'?'\\':'/';}
function insidePath(root,path){
  const norm=(p)=>p.replace(/[\\/]+$/,'').toLowerCase();
  const r=norm(root),p=norm(path);
  return p===r||p.startsWith(r+sepFor());
}
function mapMediaError(e){
  const m=typeof e?.message==='string'?e.message:e?.code;
  if(m==='UNSAFE_MEDIA_PATH'||m==='UNSAFE_MEDIA_FILE')return 'MEDIA_PATH_REJECTED';
  if(m==='BAD_MEDIA_DESCRIPTOR')return 'BAD_RESULT';
  if(m==='MEDIA_HASH_MISMATCH'||m==='MEDIA_CHANGED'||m==='MEDIA_CHANGED_OR_LIMIT')return 'MEDIA_CHANGED';
  if(m==='MEDIA_TOKEN_LIMIT')return 'MEDIA_BUSY';
  if(m==='BAD_REGISTRY_CONFIG'||m==='BAD_ROOT')return 'MEDIA_REJECTED';
  return 'MEDIA_REJECTED';
}
function mediaError(code){const e=new Error(code);e.code=code;return e;}

function reject(code){const e=new Error(code);e.code=code;throw e;}

export function createProjectTokenStore(){
  const entries=new Map(); // token -> {kind,paths,names,created}
  const lifetimeMs=60*60*1000;
  const sweep=()=>{const now=Date.now();for(const [t,e]of entries)if(now-e.created>lifetimeMs)entries.delete(t);};
  function isValidName(n){
    if(typeof n!=='string'||n.length===0||n.length>=512)return false;
    if(n==='.'||n==='..')return false;
    if(n.includes('/')||n.includes('\\'))return false;
    if(n.includes('\x00'))return false;
    return true;
  }
  function mint(kind,paths,names){
    if(!DIALOG_KINDS.has(kind))reject('DIALOG_KIND');
    if(!Array.isArray(paths)||paths.length===0||paths.length>DROP_MAX)reject('DIALOG_PATHS');
    for(const p of paths){if(typeof p!=='string'||!isAbsolute(p)||p.includes('\x00'))reject('DIALOG_PATH');}
    if(!Array.isArray(names)||names.length!==paths.length)reject('DIALOG_NAMES');
    for(const n of names)if(!isValidName(n))reject('DIALOG_NAMES');
    sweep();
    const token=randomBytes(32).toString('hex');
    entries.set(token,{kind,paths:paths.slice(),names:names.slice(),created:Date.now()});
    return {token,names:names.slice()};
  }
  function resolve(kind,token){
    if(!DIALOG_KINDS.has(kind))reject('DIALOG_KIND');
    if(typeof token!=='string'||!TOKEN_HASH_RE.test(token))reject('BAD_TOKEN');
    sweep();
    const e=entries.get(token);
    if(!e||e.kind!==kind)reject('BAD_TOKEN');
    return {paths:e.paths.slice(),names:e.names.slice()};
  }
  function revokeAll(){entries.clear();}
  function size(){return entries.size;}
  return {mint,resolve,revokeAll,size};
}

async function ensureDirectory(path){
  if(typeof path!=='string'||!isAbsolute(path)||path.includes('\x00'))reject('DIALOG_PATH');
  let real;
  try{real=await realpath(path);}catch{reject('DIALOG_PATH');}
  if(real!==path)reject('DIALOG_REPARSE');
  const st=await stat(real);
  if(!st.isDirectory())reject('DIALOG_NOT_DIR');
  return real;
}

async function assertEmptyDirectory(path){
  await ensureDirectory(path);
  const list=await readdir(path);
  if(list.length!==0)reject('DIALOG_DIR_NOT_EMPTY');
  return path;
}

async function assertSourceFile(path){
  if(typeof path!=='string'||!isAbsolute(path)||path.includes('\x00'))reject('DIALOG_PATH');
  let real;
  try{real=await realpath(path);}catch{reject('DIALOG_PATH');}
  const st=await stat(real);
  if(!st.isFile())reject('DIALOG_NOT_FILE');
  if(st.size<=0)reject('DIALOG_EMPTY_FILE');
  return {real};
}

function sanitizeParams(params){
  if(params===undefined||params===null)return {};
  if(typeof params!=='object'||Array.isArray(params))reject('BAD_PARAMS');
  const proto=Object.getPrototypeOf(params);
  if(proto!==Object.prototype&&proto!==null)reject('BAD_PARAMS');
  for(const k of Object.keys(params))if(FORBIDDEN_PARAM_KEYS.has(k))reject('PARAMS_FORBIDDEN');
  return params;
}

function sanitizeName(value){
  if(typeof value!=='string'||value.length===0||value.length>=512)return null;
  if(value.includes('/')||value.includes('\\')||value.includes('\x00'))return null;
  if(value.includes(':'))return null;
  // eslint-disable-next-line no-control-regex
  if(/[\x00-\x1f]/.test(value))return null;
  if(value==='.'||value==='..')return null;
  return value;
}

function sanitizeZipName(value){
  const name=sanitizeName(value);
  if(!name)return null;
  if(/(^|[\\/])\.\.?([\\/]|$)/.test(name))return null;
  if(!/\.zip$/i.test(name))return null;
  return name;
}

function isAudioArtifactPath(path){
  const m=/\.(wav|flac)$/i.exec(typeof path==='string'?path:'');
  return Boolean(m);
}
function buildPublicUrl(token){
  if(typeof token!=='string'||!TOKEN_HASH_RE.test(token))reject('BAD_RESULT');
  return `foley://media/asset/${token}`;
}

function extractTokenFromPublicUrl(url){
  if(typeof url!=='string'||url.length>512)return null;
  const m=/^foley:\/\/media(\/asset\/[a-f0-9]{64})$/.exec(url);
  if(!m)return null;
  const p=PUBLIC_MEDIA_PATH_RE.exec(m[1]);
  return p?p[1]:null;
}

export function createBridge(opts){
  const {
    client,compiled,dialogs,validateParams,validateResult,
  }=opts;
  if(!client||typeof client.call!=='function')throw new Error('BRIDGE_NO_CLIENT');
  if(!dialogs||typeof dialogs.show!=='function'||typeof dialogs.save!=='function')throw new Error('BRIDGE_NO_DIALOGS');
  if(typeof validateParams!=='function'||typeof validateResult!=='function')throw new Error('BRIDGE_NO_VALIDATOR');
  if(!compiled||typeof compiled!=='object')throw new Error('BRIDGE_NO_CONTRACT');

  let tokens=opts.tokens&&typeof opts.tokens.mint==='function'&&typeof opts.tokens.resolve==='function'&&typeof opts.tokens.revokeAll==='function'
    ?opts.tokens
    :createProjectTokenStore();

  let projectId=null;
  let projectEpoch=null;
  let frozenCode=null;
  let openedRoot=null;
  let registry=null;
  let registryRoot=null;
  let lastToken=null;
  let mediaInFlight=0;
  let lastMediaCode=null;
  let closed=false;
  let registryGen=0;
  let sessionGen=0;

  const createRegistry=typeof opts.createRegistry==='function'?opts.createRegistry:null;
  const injectedRegistry=opts.registry;
  if(!createRegistry&&!injectedRegistry)throw new Error('BRIDGE_NO_REGISTRY');

  function freeze(code){if(!frozenCode)frozenCode=code;}

  function parseMarkdown(markdown){
    if(typeof markdown!=='string'||markdown.length===0)reject('BAD_PARAMS');
    if(UTF8.encode(markdown).length>MARKDOWN_MAX_BYTES)reject('MARKDOWN_TOO_LARGE');
    let ast;
    try{ast=unified().use(remarkParse).use(remarkGfm).parse(markdown);}
    catch{reject('MARKDOWN_PARSE');}
    try{return extractRequests(ast);}
    catch(e){
      const code=typeof e?.message==='string'&&/^[A-Z0-9_]{1,80}$/.test(e.message)?e.message:'MARKDOWN_PARSE';
      reject(code);
    }
  }

  function requireProject(){if(!projectId)reject('NO_PROJECT');}

  async function ensureRegistry(){
    if(closed)reject('CONTROLLER_UNAVAILABLE');
    if(registry)return registry;
    if(!createRegistry){registry=injectedRegistry;return registry;}
    if(!openedRoot||!isAbsolute(openedRoot))reject('NO_PROJECT');
    const root=openedRoot;
    const gen=++registryGen;
    if(registryRoot&&registryRoot!==root){registry=null;}
    registryRoot=root;
    const created=await createRegistry(root);
    if(gen!==registryGen||closed){try{created&&created.clear&&created.clear();}catch{/*ignore*/}reject(closed?'CONTROLLER_UNAVAILABLE':'MEDIA_BUSY');}
    if(!created||typeof created.register!=='function'||typeof created.handle!=='function'||typeof created.revoke!=='function'||typeof created.clear!=='function'){
      throw mediaError('BAD_RESULT');
    }
    if(registry&&registry!==created){/* late duplicate */try{created.clear();}catch{/*ignore*/}}
    registry=created;
    return registry;
  }

  async function revokeMedia(){
    const reg=registry;
    lastToken=null;
    registryGen++;
    sessionGen++;
    registry=null;
    registryRoot=null;
    if(!reg)return;
    try{reg.clear();}catch{/*ignore*/}
  }

  async function handleChoose(kind){
    if(frozenCode)reject(frozenCode);
    if(!DIALOG_KINDS.has(kind))reject('DIALOG_KIND');
    if(kind==='create'){
      const res=await dialogs.show('create',{properties:['openDirectory','createDirectory','promptToCreate'],title:'Neues Projektverzeichnis wählen'});
      if(!res||res.canceled||!Array.isArray(res.filePaths)||res.filePaths.length!==1)return null;
      const real=await ensureDirectory(res.filePaths[0]);
      await assertEmptyDirectory(real);
      const base=sanitizeName(basename(real));
      if(!base)reject('DIALOG_NAMES');
      return tokens.mint('create',[real],[base]);
    }
    if(kind==='open'){
      const res=await dialogs.show('open',{properties:['openDirectory'],title:'Projektverzeichnis öffnen'});
      if(!res||res.canceled||!Array.isArray(res.filePaths)||res.filePaths.length!==1)return null;
      const real=await ensureDirectory(res.filePaths[0]);
      const base=sanitizeName(basename(real));
      if(!base)reject('DIALOG_NAMES');
      return tokens.mint('open',[real],[base]);
    }
    if(kind==='files'){
      const res=await dialogs.show('files',{properties:['openFile','multiSelections'],title:'Quellen auswählen',filters:[{name:'Audio/Video',extensions:['wav','flac','mp3','ogg','m4a','aac','mp4','mov','mkv','m4v','webm','aif','aiff']}]});
      if(!res||res.canceled||!Array.isArray(res.filePaths)||res.filePaths.length===0)return null;
      if(res.filePaths.length>DROP_MAX)reject('DIALOG_TOO_MANY');
      const paths=[];const names=[];
      for(const p of res.filePaths){
        const info=await assertSourceFile(p);
        const base=sanitizeName(basename(info.real));
        if(!base)reject('DIALOG_NAMES');
        paths.push(info.real);names.push(base);
      }
      return tokens.mint('files',paths,names);
    }
    if(kind==='folder'){
      const res=await dialogs.show('folder',{properties:['openDirectory','multiSelections'],title:'Ordner auswählen'});
      if(!res||res.canceled||!Array.isArray(res.filePaths)||res.filePaths.length===0)return null;
      if(res.filePaths.length>DROP_MAX)reject('DIALOG_TOO_MANY');
      const paths=[];const names=[];
      for(const p of res.filePaths){
        const real=await ensureDirectory(p);
        const base=sanitizeName(basename(real));
        if(!base)reject('DIALOG_NAMES');
        paths.push(real);names.push(base);
      }
      return tokens.mint('folder',paths,names);
    }
    if(kind==='target'){
      const res=await dialogs.show('target',{properties:['openDirectory','createDirectory'],title:'Ziel wählen'});
      if(!res||res.canceled||!Array.isArray(res.filePaths)||res.filePaths.length!==1)return null;
      const real=await ensureDirectory(res.filePaths[0]);
      const base=sanitizeName(basename(real));
      if(!base)reject('DIALOG_NAMES');
      return tokens.mint('target',[real],[base]);
    }
    return reject('DIALOG_KIND');
  }

  async function handleDrop(files){
    if(frozenCode)reject(frozenCode);
    if(!Array.isArray(files)||files.length===0||files.length>DROP_MAX)reject('DROP_INVALID');
    // Preload passes webUtils.getPathForFile(file); we re-verify on disk.
    const paths=[];const names=[];
    for(const raw of files){
      if(typeof raw!=='string'||!isAbsolute(raw)||raw.includes('\x00'))reject('DROP_INVALID_PATH');
      const info=await assertSourceFile(raw);
      const base=sanitizeName(basename(info.real));
      if(!base)reject('DROP_INVALID_PATH');
      paths.push(info.real);names.push(base);
    }
    return tokens.mint('files',paths,names);
  }

  async function revokeOnProjectChange(){
    tokens.revokeAll();
    await revokeMedia();
  }

  async function dispatchCall(method,params){
    if(closed)reject('CONTROLLER_UNAVAILABLE');
    if(frozenCode)reject(frozenCode);
    if(typeof method!=='string'||!ALLOWED_METHODS.has(method))reject('UNKNOWN_METHOD');
    if(!compiled[method])reject('UNKNOWN_METHOD');
    const p=sanitizeParams(params);
    const needsProject=method!=='hello'&&method!=='doctor'&&!method.startsWith('project.')&&method!=='get_state';
    if(needsProject)requireProject();
    let effective=p;
    if(method==='project.create'){
      if(!p.path_token)reject('BAD_PARAMS');
      const hit=tokens.resolve('create',p.path_token);
      if(hit.paths.length!==1)reject('BAD_TOKEN');
      await assertEmptyDirectory(hit.paths[0]);
      const n={...p,root:hit.paths[0]};delete n.path_token;
      effective=n;
    }else if(method==='project.open'){
      if(!p.path_token)reject('BAD_PARAMS');
      const hit=tokens.resolve('open',p.path_token);
      if(hit.paths.length!==1)reject('BAD_TOKEN');
      await ensureDirectory(hit.paths[0]);
      const n={...p,root:hit.paths[0]};delete n.path_token;
      effective=n;
    }else if(MARKDOWN_METHODS.has(method)&&typeof p.markdown==='string'){
      if(p.input!==undefined||p.json!==undefined)reject('PARAMS_FORBIDDEN');
      const n={...p,input:parseMarkdown(p.markdown)};
      delete n.markdown;
      effective=n;
    }else if(method==='import.preview'||method==='import.commit'){
      if(!p.path_token)reject('BAD_PARAMS');
      for(const k of ['file_limit','file_offset','listing_id','file_total'])if(p[k]!==undefined)reject('PARAMS_FORBIDDEN');
      const isFolder=p.kind==='folder';
      const hit=tokens.resolve(isFolder?'folder':'files',p.path_token);
      const n={...p,paths:hit.paths};
      if(isFolder)n.recurse=true;
      delete n.path_token;delete n.kind;
      // Folder-file paging (file_limit/file_offset/listing_id) exists only
      // for import.commit. import.preview accepts a path list and must be
      // chunked as files; otherwise the real contract rejects those fields.
      const pagedFolder=method==='import.commit'&&isFolder;
      if(pagedFolder||hit.paths.length>16){
        const session=sessionGen;
        const pid=projectId;
        const guard=()=>{
          if(closed)reject('CONTROLLER_UNAVAILABLE');
          if(frozenCode)reject(frozenCode);
          if(session!==sessionGen||pid!==projectId)reject('SESSION_CHANGED');
        };
        return importWindows({method,params:n,folder:pagedFolder,client,validateParams,validateResult,guard});
      }
      effective=n;
    }else if(EXPORT_TARGET_METHODS.has(method)){
      if(!p.target_token)reject('BAD_PARAMS');
      if(p.work_root!==undefined)reject('PARAMS_FORBIDDEN');
      const hit=tokens.resolve('target',p.target_token);
      if(hit.paths.length!==1)reject('BAD_TOKEN');
      const n={...p};
      if(p.kind==='folder'||p.kind==='managed')n.target=hit.paths[0];
      else if(p.kind==='zip'){
        // Die Engine erwartet den vorhandenen Zielordner und erzeugt bzw.
        // prueft den ZIP-Dateinamen selbst. Ein Dateipfad als `target` wuerde
        // dort als fehlendes Verzeichnis scheitern.
        const filename=sanitizeZipName(typeof p.zip_name==='string'?p.zip_name:'export.zip');
        if(!filename)reject('BAD_PARAMS');
        n.target=hit.paths[0];
        n.zip_name=filename;
      }else reject('BAD_PARAMS');
      if(method==='export.status'&&p.kind===undefined)reject('BAD_PARAMS');
      if(method==='export.verify'){
        n.path=n.target;
      }
      if(p.work_token!==undefined){
        const w=tokens.resolve('target',p.work_token);
        if(w.paths.length!==1)reject('BAD_TOKEN');
        n.work_root=w.paths[0];
      }
      delete n.target_token;delete n.work_token;
      if(method==='export.preview'||method==='export.start'){/* zip_name bleibt fuer die Engine erhalten */}
      else delete n.zip_name;
      if(method==='export.verify'){
        if(p.kind==='zip'){
          const filename=sanitizeZipName(typeof p.zip_name==='string'?p.zip_name:'export.zip');
          if(!filename)reject('BAD_PARAMS');
          n.path=resolve(hit.paths[0],filename);
        }else{
          n.path=n.target;
        }
        delete n.target;delete n.kind;
      }
      effective=n;
    }
    validateParams(method,effective);
    let result;
    try{
      result=await client.call(method,effective,LONG_CALL_METHODS.has(method)?LONG_CALL_TIMEOUT_MS:120000);
    }catch(e){
      if(e&&e.code==='TIMEOUT')reject('STATUS_UNKNOWN');
      if(e&&e.code==='CONTROLLER_UNAVAILABLE'){freeze('CONTROLLER_UNAVAILABLE');reject('CONTROLLER_UNAVAILABLE');}
      if(e&&typeof e.code==='string'){const err=new Error(String(e.message||e.code));err.code=e.code;throw err;}
      freeze('CONTROLLER_UNAVAILABLE');reject('CONTROLLER_UNAVAILABLE');
    }
    validateResult(method,result);
    if(method==='project.create'||method==='project.open'){
      if(!result||typeof result.project_id!=='string')reject('BAD_RESULT');
      const nextRoot=typeof effective.root==='string'?effective.root:null;
      const nextEpoch=typeof result.epoch==='string'?result.epoch:null;
      projectId=result.project_id;
      projectEpoch=nextEpoch;
      openedRoot=nextRoot;
      await revokeOnProjectChange();
    }else if(method==='project.close'){
      await revokeOnProjectChange();
      projectId=null;projectEpoch=null;openedRoot=null;
    }
    return result;
  }

  async function dispatchMedia(artifactId){
    if(closed)reject('CONTROLLER_UNAVAILABLE');
    if(frozenCode)reject(frozenCode);
    requireProject();
    if(typeof artifactId!=='string'||artifactId.length===0||artifactId.length>200||/[/\\\x00]/.test(artifactId))reject('BAD_PARAMS');
    if(artifactId==='.'||artifactId==='..'||/(^|[.:])\.\.([.:]|$)/.test(artifactId))reject('BAD_PARAMS');
    if(mediaInFlight>0)reject('MEDIA_BUSY');
    mediaInFlight++;
    const session=sessionGen;
    try{
      let info;
      lastMediaCode=null;
      try{info=await client.call('media.info',{artifact_id:artifactId},30000);}
      catch(e){if(e&&e.code==='TIMEOUT')reject('STATUS_UNKNOWN');if(e&&typeof e.code==='string'){const err=new Error(String(e.message||e.code));err.code=e.code;throw err;}reject('CONTROLLER_UNAVAILABLE');}
      validateResult('media.info',info);
      if(!info||info.artifact_id!==artifactId)reject('BAD_RESULT');
      if(!isAbsolute(info.path)||info.path.includes('\x00'))reject('BAD_RESULT');
      if(!isAudioArtifactPath(info.path))reject('MEDIA_PATH_REJECTED');
      if(!TOKEN_HASH_RE.test(info.sha256))reject('BAD_RESULT');
      // Reject reparse/escape: canonicalize once in Main before the registry sees it.
      let canonical;
      try{canonical=await realpath(resolve(info.path));}
      catch{reject('BAD_RESULT');}
      if(openedRoot){
        let rootReal;
        try{rootReal=await realpath(openedRoot);}catch{reject('BAD_RESULT');}
        if(!insidePath(rootReal,canonical))reject('BAD_RESULT');
      }
      if(session!==sessionGen||closed||frozenCode)reject(closed?'CONTROLLER_UNAVAILABLE':(frozenCode||'MEDIA_REJECTED'));
      const reg=await ensureRegistry();
      if(session!==sessionGen||closed||frozenCode)reject(closed?'CONTROLLER_UNAVAILABLE':(frozenCode||'MEDIA_REJECTED'));
      let regResult;
      try{regResult=await reg.register({path:canonical,sha256:info.sha256});}
      catch(e){throw mediaError(mapMediaError(e));}
      const token=regResult&&regResult.token;
      if(typeof token!=='string'||!TOKEN_HASH_RE.test(token))reject('BAD_RESULT');
      if(session!==sessionGen||closed||frozenCode){
        try{reg.revoke(token);}catch{/*ignore*/}
        reject(closed?'CONTROLLER_UNAVAILABLE':(frozenCode||'MEDIA_REJECTED'));
      }
      if(regResult.url!==undefined&&regResult.url!==null){
        const m=typeof regResult.url==='string'?REGISTRY_MEDIA_RE.exec(regResult.url):null;
        if(!m||m[1]!==token){try{reg.revoke(token);}catch{/*ignore*/}reject('BAD_RESULT');}
      }
      if(lastToken&&lastToken!==token){try{reg.revoke(lastToken);}catch{/*ignore*/}}
      lastToken=token;
      return {url:buildPublicUrl(token),token};
    }catch(e){
      lastMediaCode=typeof e?.code==='string'&&/^[A-Z0-9_]{1,80}$/.test(e.code)?e.code:null;
      throw e;
    }finally{mediaInFlight--;}
  }

  async function dispatch(payload){
    if(closed)reject('CONTROLLER_UNAVAILABLE');
    if(!payload||typeof payload!=='object'||Array.isArray(payload))reject('BAD_PAYLOAD');
    const {method,params,kind,paths,artifact_id}=payload;
    if(method==='os.choose'){
      const out=await handleChoose(kind);
      if(out===null)return null;
      return {token:out.token,names:out.names.slice()};
    }
    if(method==='os.drop'){
      if(!Array.isArray(paths))reject('BAD_PAYLOAD');
      const out=await handleDrop(paths);
      return {token:out.token,names:out.names.slice()};
    }
    if(method==='media.url'){
      try{
        const out=await dispatchMedia(artifact_id);
        return {url:out.url};
      }catch(e){
        if(e&&typeof e.code==='string')throw e;
        if(lastMediaCode){reject(lastMediaCode);}
        throw e;
      }
    }
    if(typeof method!=='string')reject('BAD_PAYLOAD');
    return dispatchCall(method,params);
  }

  async function handleMedia(request){
    if(!request||typeof request!=='object'||typeof request.url!=='string')return new Response(null,{status:404});
    if(!lastToken)return new Response(null,{status:404});
    const token=extractTokenFromPublicUrl(request.url);
    if(!token||token!==lastToken)return new Response(null,{status:404});
    const reg=registry;
    if(!reg)return new Response(null,{status:404});
    let bridged;
    try{bridged=new Request(`foley-media://asset/${token}`,request);}
    catch{return new Response(null,{status:404});}
    if(token!==lastToken)return new Response(null,{status:404});
    try{return await reg.handle(bridged);}
    catch{return new Response(null,{status:404});}
  }

  function resetRenderer(){
    if(closed)return;
    const reg=registry;
    lastToken=null;
    registryGen++;
    sessionGen++;
    registry=null;
    registryRoot=null;
    tokens.revokeAll();
    if(reg){try{reg.clear();}catch{/*ignore*/}}
  }
  function close(){
    if(closed)return;
    closed=true;
    tokens.revokeAll();
    const reg=registry;
    registry=null;
    registryRoot=null;
    registryGen++;
    sessionGen++;
    lastToken=null;
    if(reg){try{reg.clear();}catch{/*ignore*/}}
  }

  return {
    dispatch,freeze,resetRenderer,close,handleMedia,ensureRegistry,
    projectId:()=>projectId,projectEpoch:()=>projectEpoch,
  };
}
