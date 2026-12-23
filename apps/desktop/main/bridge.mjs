// Main-process bridge: capability tokens, dialogs, schema-gated controller calls, media.
// No backdoors; tests inject fakes by constructing createBridge directly.
import {stat,readdir,realpath} from 'node:fs/promises';
import {randomBytes} from 'node:crypto';
import {isAbsolute,resolve,basename,dirname,join,sep} from 'node:path';
import {unified} from 'unified';
import remarkParse from 'remark-parse';
import remarkGfm from 'remark-gfm';
import {extractRequests} from './lib/request_ast.mjs';
import {isLang,mainText,setMainLang} from './lib/main_text.mjs';
import {expandPaths,importWindows,MAX_FILES,SUPPORTED_EXTENSIONS} from './lib/import_windows.mjs';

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
const DROP_MAX=MAX_FILES;
const EXPORT_RUN_RE=/^foley-export-\d{8}T\d{6}Z-[0-9a-f]{8}$/;
const MARKDOWN_MAX_BYTES=900*1024;
// Import/Export verarbeiten viele Dateien und verifizieren jedes Artefakt.
// Die Grenze ist bewusst endlich, aber groß genug für 500er-Auswahlen.
const LONG_CALL_TIMEOUT_MS=15*60*1000;
const LONG_CALL_METHODS=new Set([
  'import.preview','import.commit','export.preview','export.prepare','export.start',
  'export.recover','export.verify','project.backup','recovery.reconcile',
  'loop.propose','loop.render',
]);
// Eine beschaeftigte Engine darf den Sprachwechsel nicht aufhalten.
const LANGUAGE_TIMEOUT_MS=3000;
const UTF8=new TextEncoder();
const TOKEN_HASH_RE=/^[a-f0-9]{64}$/;
// Public media URL bound to the registry reverse-proxy scheme (main/index.mjs).
const REGISTRY_MEDIA_RE=/^foley-media:\/\/asset\/([a-f0-9]{64})$/;
const FORBIDDEN_PARAM_KEYS=new Set(['path','root_path','target_path','files','root','paths','target']);
const MARKDOWN_METHODS=new Set(['request.parse','request.commit']);

function insidePath(root,path){
  const norm=(p)=>p.replace(/[\\/]+$/,'').toLowerCase();
  const r=norm(root),p=norm(path);
  return p===r||p.startsWith(r+sep);
}
function mapMediaError(e){
  const m=typeof e?.message==='string'?e.message:e?.code;
  if(m==='UNSAFE_MEDIA_PATH'||m==='UNSAFE_MEDIA_FILE')return 'MEDIA_PATH_REJECTED';
  if(m==='BAD_MEDIA_DESCRIPTOR')return 'BAD_RESULT';
  if(m==='MEDIA_TOO_LARGE')return 'MEDIA_TOO_LARGE';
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
    e.created=Date.now(); // ein offener Dialog darf seine Auswahl nicht verlieren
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
  if(value.length===0||value.length>=512)return null;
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
  if(!/\.zip$/i.test(name))return null;
  return name;
}

// Ein Ordner-Export liegt in einem eigenen Unterordner des Ziels. Ohne Namen
// ist der juengste gemeint, sofern das Ziel nicht selbst ein Export ist.
async function exportFolder(target,runName){
  if(runName!==undefined){
    const name=typeof runName==='string'?sanitizeName(runName):null;
    if(!name)reject('BAD_PARAMS');
    return join(target,name);
  }
  let entries;
  try{entries=await readdir(target,{withFileTypes:true});}catch{return target;}
  if(entries.some(e=>e.name==='manifest.json'))return target;
  const runs=entries.filter(e=>e.isDirectory()&&EXPORT_RUN_RE.test(e.name)).map(e=>e.name).sort();
  return runs.length?join(target,runs[runs.length-1]):target;
}

function isAudioArtifactPath(path){
  const m=/\.(wav|flac)$/i.exec(path);
  return Boolean(m);
}
function buildPublicUrl(token){
  return `foley://media/asset/${token}`;
}

function extractTokenFromPublicUrl(url){
  if(url.length>512)return null;
  const m=/^foley:\/\/media\/asset\/([a-f0-9]{64})$/.exec(url);
  return m?m[1]:null;
}

export function createBridge(opts){
  const {
    client,compiled,dialogs,validateParams,validateResult,
  }=opts;
  if(!client||typeof client.call!=='function')throw new Error('BRIDGE_NO_CLIENT');
  if(!dialogs||typeof dialogs.show!=='function')throw new Error('BRIDGE_NO_DIALOGS');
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

  let lastToken=null;
  let mediaInFlight=0;
  let lastMediaCode=null;
  let closed=false;
  let registryGen=0;
  let sessionGen=0;
  const memory=opts.memory??null;
  // FFmpeg in den Einstellungen: {info, choose, restart}, von Main gestellt.
  const toolsApi=opts.tools&&typeof opts.tools.info==='function'&&typeof opts.tools.choose==='function'&&typeof opts.tools.restart==='function'
    ?opts.tools:null;
  const listings=new Map(); // Import-Token -> aufgeloeste Dateiliste
  const mediaSeen=new Map(); // Artefakt -> zuletzt von der Engine gepruefte Datei
  let importProgress=null;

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
    const created=await createRegistry(root);
    if(gen!==registryGen||closed){try{created&&created.clear&&created.clear();}catch{/*ignore*/}reject(closed?'CONTROLLER_UNAVAILABLE':'MEDIA_BUSY');}
    if(!created||typeof created.register!=='function'||typeof created.handle!=='function'||typeof created.revoke!=='function'||typeof created.clear!=='function'){
      throw mediaError('BAD_RESULT');
    }
    registry=created;
    return registry;
  }

  function forgetSession(){
    lastToken=null;
    registryGen++;
    sessionGen++;
    registry=null;
    listings.clear();
    mediaSeen.clear();
  }

  async function revokeMedia(){
    const reg=registry;
    forgetSession();
    if(!reg)return;
    try{reg.clear();}catch{/*ignore*/}
  }

  const DIR_KEY={create:'project',open:'project',files:'import',folder:'import',target:'export'};
  const startDir=(kind)=>{const defaultPath=memory?.dir(DIR_KEY[kind]);return defaultPath?{defaultPath}:{};};

  async function handleChoose(kind){
    if(frozenCode)reject(frozenCode);
    if(!DIALOG_KINDS.has(kind))reject('DIALOG_KIND');
    if(kind==='create'){
      const res=await dialogs.show('create',{...startDir('create'),properties:['openDirectory','createDirectory','promptToCreate'],title:mainText('dialogCreate')});
      if(!res||res.canceled||!Array.isArray(res.filePaths)||res.filePaths.length!==1)return null;
      const real=await ensureDirectory(res.filePaths[0]);
      await assertEmptyDirectory(real);
      const base=sanitizeName(basename(real));
      if(!base)reject('DIALOG_NAMES');
      memory?.setDir('project',dirname(real));
      return tokens.mint('create',[real],[base]);
    }
    if(kind==='open'){
      const res=await dialogs.show('open',{...startDir('open'),properties:['openDirectory'],title:mainText('dialogOpen')});
      if(!res||res.canceled||!Array.isArray(res.filePaths)||res.filePaths.length!==1)return null;
      const real=await ensureDirectory(res.filePaths[0]);
      const base=sanitizeName(basename(real));
      if(!base)reject('DIALOG_NAMES');
      memory?.setDir('project',dirname(real));
      return tokens.mint('open',[real],[base]);
    }
    if(kind==='files'){
      const res=await dialogs.show('files',{...startDir('files'),properties:['openFile','multiSelections'],title:mainText('dialogFiles'),filters:[{name:mainText('filterMedia'),extensions:[...SUPPORTED_EXTENSIONS]}]});
      if(!res||res.canceled||!Array.isArray(res.filePaths)||res.filePaths.length===0)return null;
      if(res.filePaths.length>DROP_MAX)reject('DIALOG_TOO_MANY');
      const paths=[];const names=[];
      for(const p of res.filePaths){
        const info=await assertSourceFile(p);
        const base=sanitizeName(basename(info.real));
        if(!base)reject('DIALOG_NAMES');
        paths.push(info.real);names.push(base);
      }
      memory?.setDir('import',dirname(paths[0]));
      return tokens.mint('files',paths,names);
    }
    if(kind==='folder'){
      const res=await dialogs.show('folder',{...startDir('folder'),properties:['openDirectory','multiSelections'],title:mainText('dialogFolder')});
      if(!res||res.canceled||!Array.isArray(res.filePaths)||res.filePaths.length===0)return null;
      if(res.filePaths.length>DROP_MAX)reject('DIALOG_TOO_MANY');
      const paths=[];const names=[];
      for(const p of res.filePaths){
        const real=await ensureDirectory(p);
        const base=sanitizeName(basename(real));
        if(!base)reject('DIALOG_NAMES');
        paths.push(real);names.push(base);
      }
      memory?.setDir('import',dirname(paths[0]));
      return tokens.mint('folder',paths,names);
    }
    if(kind==='target'){
      const res=await dialogs.show('target',{...startDir('target'),properties:['openDirectory','createDirectory'],title:mainText('dialogTarget')});
      if(!res||res.canceled||!Array.isArray(res.filePaths)||res.filePaths.length!==1)return null;
      const real=await ensureDirectory(res.filePaths[0]);
      const base=sanitizeName(basename(real));
      if(!base)reject('DIALOG_NAMES');
      memory?.setDir('export',real);
      return tokens.mint('target',[real],[base]);
    }
  }

  async function handleDrop(files){
    if(frozenCode)reject(frozenCode);
    if(!Array.isArray(files)||files.length===0)reject('DROP_INVALID');
    if(files.length>DROP_MAX)reject('TOO_MANY_FILES');
    // Preload passes webUtils.getPathForFile(file); we re-verify on disk.
    const paths=[];const names=[];let kind='files';
    for(const raw of files){
      if(typeof raw!=='string'||!isAbsolute(raw)||raw.includes('\x00'))reject('DROP_INVALID_PATH');
      let isDir=false;
      try{isDir=(await stat(raw)).isDirectory();}catch{reject('DIALOG_PATH');}
      const real=isDir?await ensureDirectory(raw):(await assertSourceFile(raw)).real;
      const base=sanitizeName(basename(real));
      if(!base)reject('DROP_INVALID_PATH');
      if(isDir)kind='folder';
      paths.push(real);names.push(base);
    }
    return {...tokens.mint(kind,paths,names),kind};
  }

  // --- Erinnerung -----------------------------------------------------------

  async function mintRemembered(kind,path){
    try{
      const real=await ensureDirectory(path);
      return tokens.mint(kind,[real],[sanitizeName(basename(real))??real]);
    }catch{return null;}
  }

  async function handleRecent(){
    const out=[];
    for(const p of memory?.projects()??[]){
      // Verschwundene Ordner nicht anbieten, aber auch nicht vergessen: ein
      // externes Laufwerk kann wiederkommen.
      try{if(!(await stat(p.path)).isDirectory())continue;}catch{continue;}
      out.push({id:p.id,name:p.name||basename(p.path),folder:p.path});
    }
    return out;
  }

  async function handleRecentOpen(id){
    if(frozenCode)reject(frozenCode);
    const hit=memory?.projects().find(p=>p.id===id);
    if(!hit)reject('PROJECT_MISSING');
    const token=await mintRemembered('open',hit.path);
    if(!token)reject('PROJECT_MISSING');
    return token;
  }

  async function handleExportMemory(){
    if(frozenCode)reject(frozenCode);
    requireProject();
    const hit=memory?.target(projectId);
    if(!hit)return null;
    const target=await mintRemembered('target',hit.target);
    if(!target)return null;
    return {kind:hit.kind,target,work:hit.work?await mintRemembered('target',hit.work):null};
  }

  // --- Sprache ---------------------------------------------------------------

  // Gilt auch ohne Projekt. Antwortet die Engine nicht, wechselt die Oberflaeche
  // trotzdem; `engine` sagt dem Renderer, ob auch sie umgestellt hat.
  async function handleLanguage(params){
    const {lang}=sanitizeParams(params);
    if(!isLang(lang))reject('BAD_PARAMS');
    memory?.setLang(lang);
    setMainLang(lang);
    let engine=false;
    try{engine=(await client.call('ui.language',{lang},LANGUAGE_TIMEOUT_MS))?.lang===lang;}
    catch{/* bleibt false; einen toten Controller meldet der naechste Aufruf */}
    return {lang,engine};
  }

  // --- FFmpeg in den Einstellungen --------------------------------------------

  // Gilt auch ohne Projekt. Der Renderer bekommt Pfad und Version zur Anzeige;
  // er nennt selbst nie einen Pfad, die Ordnerauswahl oeffnet Main.
  async function handleTools(){
    if(!toolsApi)return null;
    return toolsApi.info();
  }
  async function handleToolsChoose(){
    if(frozenCode)reject(frozenCode);
    if(!toolsApi)reject('TOOLS_NOT_CHANGEABLE');
    return toolsApi.choose();
  }
  function handleRestart(){
    if(!toolsApi)reject('TOOLS_NOT_CHANGEABLE');
    toolsApi.restart();
    return {ok:true};
  }

  // --- Import ---------------------------------------------------------------

  async function handleImport(method,p){
    if(!p.path_token)reject('BAD_PARAMS');
    for(const k of ['file_limit','file_offset','listing_id','file_total','stream_index'])if(p[k]!==undefined)reject('PARAMS_FORBIDDEN');
    const streams=p.streams??{};
    if(typeof streams!=='object'||Array.isArray(streams)
      ||!Object.entries(streams).every(([k,v])=>/^\d{1,3}$/.test(k)&&Number.isInteger(v)&&v>=0))reject('BAD_STREAM_INDEX');
    const session=sessionGen;
    const pid=projectId;
    const guard=()=>{
      if(closed)reject('CONTROLLER_UNAVAILABLE');
      if(frozenCode)reject(frozenCode);
      if(session!==sessionGen||pid!==projectId)reject('SESSION_CHANGED');
    };
    const hit=tokens.resolve(p.kind==='folder'?'folder':'files',p.path_token);
    // Der Import nimmt genau die Liste der Vorschau; darauf beziehen sich die
    // Tonspuren in `streams`.
    let list=method==='import.commit'?listings.get(p.path_token):undefined;
    if(!list){
      try{list=await expandPaths(hit.paths);}
      catch(e){if(typeof e?.code==='string')reject(e.code);throw e;}
      guard();
      listings.set(p.path_token,list);
    }
    const params={...p,paths:list.paths,recurse:false};
    delete params.path_token;delete params.kind;delete params.streams;
    if(!list.paths.length){
      validateParams(method,{...params,paths:hit.paths});
      return {items:[],errors:list.errors.slice()};
    }
    try{
      const out=await importWindows({method,params,sizes:list.sizes,streams,client,validateParams,validateResult,guard,
        onProgress:(state)=>{importProgress=state;}});
      return {items:out.items,errors:[...list.errors,...out.errors]};
    }catch(e){
      if(e?.code==='CONTROLLER_UNAVAILABLE')freeze('CONTROLLER_UNAVAILABLE');
      throw e;
    }finally{importProgress=null;}
  }

  async function revokeOnProjectChange(){
    tokens.revokeAll();
    await revokeMedia();
  }

  async function dispatchCall(method,params){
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
      // Ohne Namen hiesse jedes Projekt gleich; der Ordnername unterscheidet sie.
      const n={name:hit.names[0].slice(0,200),...p,root:hit.paths[0]};delete n.path_token;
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
      return handleImport(method,p);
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
        }else n.path=p.kind==='folder'?await exportFolder(n.target,p.run_name):n.target;
        delete n.target;delete n.kind;delete n.run_name;
      }
      effective=n;
    }
    validateParams(method,effective);
    // Vor dem Aufruf: gerade nach einem abgebrochenen Export wird das Ziel gebraucht.
    if(method==='export.start')memory?.setTarget(projectId,{kind:effective.kind,target:effective.target,work:effective.work_root});
    let result;
    try{
      result=await client.call(method,effective,LONG_CALL_METHODS.has(method)?LONG_CALL_TIMEOUT_MS:120000);
    }catch(e){
      if(e&&e.code==='TIMEOUT')reject('STATUS_UNKNOWN');
      if(e&&e.code==='CONTROLLER_UNAVAILABLE'){freeze('CONTROLLER_UNAVAILABLE');reject('CONTROLLER_UNAVAILABLE');}
      if(e&&typeof e.code==='string')throw e;
      freeze('CONTROLLER_UNAVAILABLE');reject('CONTROLLER_UNAVAILABLE');
    }
    validateResult(method,result);
    if(method==='project.create'||method==='project.open'){
      if(!result||typeof result.project_id!=='string')reject('BAD_RESULT');
      const nextRoot=effective.root;
      const nextEpoch=typeof result.epoch==='string'?result.epoch:null;
      projectId=result.project_id;
      projectEpoch=nextEpoch;
      openedRoot=nextRoot;
      await revokeOnProjectChange();
      // 'Projekt' ist der Vorgabename der Engine und sagt nichts aus.
      memory?.rememberProject(nextRoot,typeof result.name==='string'&&result.name&&result.name!=='Projekt'?result.name:basename(nextRoot));
    }else if(method==='export.verify'){
      return {...result,checked:basename(effective.path)};
    }else if(method==='project.close'){
      await revokeOnProjectChange();
      projectId=null;projectEpoch=null;openedRoot=null;
    }
    return result;
  }

  async function dispatchMedia(artifactId){
    if(frozenCode)reject(frozenCode);
    requireProject();
    if(typeof artifactId!=='string'||artifactId.length===0||artifactId.length>200||/[/\\\x00]/.test(artifactId))reject('BAD_PARAMS');
    if(artifactId==='.'||artifactId==='..'||/(^|[.:])\.\.([.:]|$)/.test(artifactId))reject('BAD_PARAMS');
    if(mediaInFlight>0)reject('MEDIA_BUSY');
    mediaInFlight++;
    const session=sessionGen;
    try{
      lastMediaCode=null;
      // Die Engine liest fuer media.info die ganze Datei. Bei unveraenderter
      // Datei gilt ihr letztes Ergebnis weiter.
      const seen=mediaSeen.get(artifactId);
      let info;
      if(seen){
        const st=await stat(seen.info.path).catch(()=>null);
        if(st&&st.size===seen.size&&st.mtimeMs===seen.mtimeMs)info=seen.info;
      }
      if(!info)try{info=await client.call('media.info',{artifact_id:artifactId},120000);}
      catch(e){if(e&&e.code==='TIMEOUT')reject('STATUS_UNKNOWN');if(e&&typeof e.code==='string')throw e;reject('CONTROLLER_UNAVAILABLE');}
      validateResult('media.info',info);
      if(!info||info.artifact_id!==artifactId)reject('BAD_RESULT');
      if(!isAbsolute(info.path)||info.path.includes('\x00'))reject('BAD_RESULT');
      if(!isAudioArtifactPath(info.path))reject('MEDIA_PATH_REJECTED');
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
      const sized=Number.isSafeInteger(info.size_bytes)?{sizeBytes:info.size_bytes}:{};
      try{regResult=await reg.register({path:canonical,sha256:info.sha256,...sized});}
      catch(e){mediaSeen.delete(artifactId);throw mediaError(mapMediaError(e));}
      if(info!==seen?.info&&info.size_bytes!==undefined){
        const st=await stat(canonical).catch(()=>null);
        if(st&&st.size===info.size_bytes){
          mediaSeen.delete(artifactId);
          mediaSeen.set(artifactId,{info,size:st.size,mtimeMs:st.mtimeMs});
          if(mediaSeen.size>1000)mediaSeen.delete(mediaSeen.keys().next().value);
        }
      }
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
      return {token:out.token,names:out.names.slice(),kind:out.kind};
    }
    if(method==='os.recent')return handleRecent();
    if(method==='os.recent.open')return handleRecentOpen(payload.id);
    if(method==='os.recent.forget'){memory?.forgetProject(payload.id);return handleRecent();}
    if(method==='os.export_memory')return handleExportMemory();
    if(method==='os.import_progress')return importProgress;
    if(method==='ui.language')return handleLanguage(params);
    if(method==='os.tools')return handleTools();
    if(method==='os.tools.choose')return handleToolsChoose();
    if(method==='os.restart')return handleRestart();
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
    let bridged;
    try{bridged=new Request(`foley-media://asset/${token}`,request);}
    catch{return new Response(null,{status:404});}
    try{return await reg.handle(bridged);}
    catch{return new Response(null,{status:404});}
  }

  function resetRenderer(){
    if(closed)return;
    const reg=registry;
    forgetSession();
    tokens.revokeAll();
    if(reg){try{reg.clear();}catch{/*ignore*/}}
  }
  function close(){
    if(closed)return;
    closed=true;
    tokens.revokeAll();
    const reg=registry;
    forgetSession();
    if(reg){try{reg.clear();}catch{/*ignore*/}}
  }

  return {
    dispatch,freeze,resetRenderer,close,handleMedia,ensureRegistry,
    projectId:()=>projectId,projectEpoch:()=>projectEpoch,
  };
}
