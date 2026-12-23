// Sandboxed preload: exposes only typed methods, no ipcRenderer, no paths, no Node.
'use strict';
const {contextBridge,ipcRenderer,webUtils}=require('electron');
const CHANNEL='studio:call';

const METHODS=new Set([
  'hello','doctor','get_state',
  'project.create','project.open','project.close','project.backup',
  'import.preview','import.commit',
  'request.parse','request.commit','request.list','request.assign','request.bulk_assign',
  'naming.preview','naming.apply',
  'batch.create','batch.start','batch.pause','batch.resume','batch.cancel','batch.retry',
  'batch.summary','jobs.list','batch.status','batch.list',
  'candidates.list','candidates.detail',
  'media.peaks',
  'tracks.list',
  'editor.commit','editor.save_draft','editor.get_draft','editor.reset',
  'proposal.list','proposal.adopt','proposal.dismiss',
  'review.set','review.bulk','review.undo','review.action',
  'loop.propose','loop.render',
  'separator.status','separator.run','separator.cancel',
  'calibration.status',
  'export.preview','export.prepare','export.start','export.status','export.verify','export.recover',
  'provenance.get',
  'settings.get','settings.set','keymap.validate',
  'recovery.inspect','recovery.reconcile',
  'ui.language',
]);

// Sprache fuer das erste Bild; Main haengt sie an die Argumente des Fensters.
const LANG=process.argv.includes('--foley-lang=de')?'de':'en';

const DIALOG_KINDS=new Set(['create','open','files','folder','target']);
const TOKEN_RE=/^[a-f0-9]{64}$/;
const ARTIFACT_RE=/^[A-Za-z0-9_.:\-]{1,200}$/;
// Wie MAX_FILES in main/lib/import_windows.mjs und MAX_FILES_PER_COMMIT der Engine.
const MAX_FILES=500;
const MEDIA_URL_RE=/^foley:\/\/media\/asset\/[a-f0-9]{64}$/;

function err(code){const e=new Error(code);e.code=code;return e;}
// Ueber die contextBridge kommt von einem Error nur `message` an. Der Code steht
// deshalb vorn, ein Text der Engine folgt nach dem Doppelpunkt.
function remoteErr(res){
  if(!res||typeof res.code!=='string'||!/^[A-Z0-9_]{1,80}$/.test(res.code))return err('INTERNAL_ERROR');
  const e=err(res.code);
  if(typeof res.message==='string'&&res.message)e.message=`${res.code}: ${res.message.slice(0,1000)}`;
  if(res.details&&typeof res.details==='object')e.details=res.details;
  return e;
}

function callSafe(method,params){
  return ipcRenderer.invoke(CHANNEL,{method,params}).then(res=>{
    if(res&&res.ok===true)return res.value;
    throw remoteErr(res);
  },()=>{throw err('IPC_FAILED');});
}
function callTop(body){
  return ipcRenderer.invoke(CHANNEL,body).then(res=>{
    if(res&&res.ok===true)return res.value;
    throw remoteErr(res);
  },()=>{throw err('IPC_FAILED');});
}

function expectObject(v){
  if(v===null||typeof v!=='object'||Array.isArray(v))throw err('BAD_ARGS');
  const proto=Object.getPrototypeOf(v);
  if(proto!==Object.prototype&&proto!==null)throw err('BAD_ARGS');
  return v;
}
function expectToken(t){
  if(typeof t!=='string'||!TOKEN_RE.test(t))throw err('BAD_TOKEN');
  return t;
}
function expectNames(n){
  if(!Array.isArray(n)||n.length>MAX_FILES)throw err('BAD_ARGS');
  for(const x of n)if(typeof x!=='string'||x.length===0||x.length>=512)throw err('BAD_ARGS');
  return n.slice();
}

function expectChoice(res){
  if(res===null||res===undefined)return null;
  if(typeof res!=='object'||typeof res.token!=='string'||!Array.isArray(res.names))throw err('BAD_OS_RESULT');
  return {token:expectToken(res.token),names:expectNames(res.names)};
}
// FFmpeg in den Einstellungen: nur Zeichenketten begrenzter Laenge und Wahrheitswerte.
function expectTool(v){
  if(v===null||v===undefined)return null;
  if(typeof v!=='object'||typeof v.path!=='string')throw err('BAD_OS_RESULT');
  return {path:v.path.slice(0,1024),version:typeof v.version==='string'?v.version.slice(0,200):''};
}
function expectTools(res){
  if(res===null||res===undefined)return null;
  if(typeof res!=='object')throw err('BAD_OS_RESULT');
  return {mode:res.mode==='installed'?'installed':'checkout',changeable:res.changeable===true,restart:res.restart===true,
    ffmpeg:expectTool(res.ffmpeg),ffprobe:expectTool(res.ffprobe)};
}
function expectToolsChange(res){
  if(res===null||typeof res!=='object')throw err('BAD_OS_RESULT');
  if(res.changed===true)return {changed:true,reason:''};
  return {changed:false,reason:typeof res.reason==='string'&&/^[A-Z0-9_]{1,80}$/.test(res.reason)?res.reason:'TOOLS_SETUP_FAILED'};
}
function expectRecent(list){
  if(!Array.isArray(list))throw err('BAD_OS_RESULT');
  return list.map(p=>({id:expectToken(p.id),name:String(p.name),folder:String(p.folder)}));
}

contextBridge.exposeInMainWorld('studio',Object.freeze({
  lang:LANG,
  call(method,params){
    if(typeof method!=='string'||!METHODS.has(method))return Promise.reject(err('BAD_METHOD'));
    let body;
    try{body=expectObject(params??{});}catch(e){return Promise.reject(e);}
    return callSafe(method,body);
  },
  choose(kind){
    if(typeof kind!=='string'||!DIALOG_KINDS.has(kind))return Promise.reject(err('BAD_KIND'));
    return callTop({method:'os.choose',kind}).then(expectChoice);
  },
  drop(files){
    if(!Array.isArray(files)||files.length===0)return Promise.reject(err('BAD_DROP'));
    if(files.length>MAX_FILES)return Promise.reject(err('TOO_MANY_FILES'));
    const paths=[];
    for(const f of files){
      // Only for trusted OS File objects, no synthetic File accepted here.
      if(!(f instanceof File))return Promise.reject(err('BAD_DROP'));
      let p;
      try{p=webUtils.getPathForFile(f);}catch{p='';}
      if(typeof p!=='string'||p.length===0||p.includes('\x00'))return Promise.reject(err('DROP_EMPTY_PATH'));
      paths.push(p);
    }
    return ipcRenderer.invoke(CHANNEL,{method:'os.drop',paths}).then(res=>{
      if(res&&res.ok===true&&res.value&&typeof res.value.token==='string'){
        return {token:expectToken(res.value.token),names:expectNames(res.value.names),
          kind:res.value.kind==='folder'?'folder':'files'};
      }
      throw remoteErr(res);
    },()=>{throw err('IPC_FAILED');});
  },
  // Zuletzt geoeffnete Projekte: Anzeige und Kennung, geoeffnet wird ueber ein Token.
  recent(){return callTop({method:'os.recent'}).then(expectRecent);},
  openRecent(id){
    if(typeof id!=='string'||!TOKEN_RE.test(id))return Promise.reject(err('BAD_TOKEN'));
    return callTop({method:'os.recent.open',id}).then(expectChoice);
  },
  forgetRecent(id){
    if(typeof id!=='string'||!TOKEN_RE.test(id))return Promise.reject(err('BAD_TOKEN'));
    return callTop({method:'os.recent.forget',id}).then(expectRecent);
  },
  exportMemory(){
    return callTop({method:'os.export_memory'}).then(res=>res?
      {kind:String(res.kind),target:expectChoice(res.target),work:expectChoice(res.work)}:null);
  },
  // Welches FFmpeg benutzt wird; in der installierten Anwendung auch aendern und neu starten.
  tools(){return callTop({method:'os.tools'}).then(expectTools);},
  chooseTools(){return callTop({method:'os.tools.choose'}).then(expectToolsChange);},
  restart(){return callTop({method:'os.restart'}).then(()=>undefined);},
  importProgress(){
    return callTop({method:'os.import_progress'}).then(res=>res?
      {done:Number(res.done),total:Number(res.total)}:null);
  },
  media(artifactId){
    if(typeof artifactId!=='string'||!ARTIFACT_RE.test(artifactId))return Promise.reject(err('BAD_ARTIFACT_ID'));
    return callTop({method:'media.url',artifact_id:artifactId}).then(res=>{
      if(!res||typeof res.url!=='string'||res.url.length>512)throw err('BAD_MEDIA_URL');
      let u;
      try{u=new URL(res.url);}catch{throw err('BAD_MEDIA_URL');}
      if(u.protocol!=='foley:'||u.host!=='media')throw err('BAD_MEDIA_URL');
      if(!MEDIA_URL_RE.test(res.url)||u.search||u.hash||u.username||u.password)throw err('BAD_MEDIA_URL');
      return res.url;
    });
  },
}));
