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
]);

const DIALOG_KINDS=new Set(['create','open','files','folder','target']);
const TOKEN_RE=/^[a-f0-9]{64}$/;
const ARTIFACT_RE=/^[A-Za-z0-9_.:\-]{1,200}$/;
const MEDIA_URL_RE=/^foley:\/\/media\/asset\/[a-f0-9]{64}$/;

function err(code){const e=new Error(code);e.code=code;return e;}

function callSafe(method,params){
  return ipcRenderer.invoke(CHANNEL,{method,params:params??{}}).then(res=>{
    if(res&&res.ok===true)return res.value;
    const code=(res&&typeof res.code==='string'&&/^[A-Z0-9_]{1,80}$/.test(res.code))?res.code:'INTERNAL_ERROR';
    throw err(code);
  },()=>{throw err('IPC_FAILED');});
}
function callTop(method,body){
  return ipcRenderer.invoke(CHANNEL,body).then(res=>{
    if(res&&res.ok===true)return res.value;
    const code=(res&&typeof res.code==='string'&&/^[A-Z0-9_]{1,80}$/.test(res.code))?res.code:'INTERNAL_ERROR';
    throw err(code);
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
  if(!Array.isArray(n)||n.length>256)throw err('BAD_ARGS');
  for(const x of n)if(typeof x!=='string'||x.length===0||x.length>=512)throw err('BAD_ARGS');
  return n.slice();
}

contextBridge.exposeInMainWorld('studio',Object.freeze({
  call(method,params){
    if(typeof method!=='string'||!METHODS.has(method))return Promise.reject(err('BAD_METHOD'));
    let body;
    try{body=expectObject(params??{});}catch(e){return Promise.reject(e);}
    return callSafe(method,body);
  },
  choose(kind){
    if(typeof kind!=='string'||!DIALOG_KINDS.has(kind))return Promise.reject(err('BAD_KIND'));
    return callTop('os.choose',{method:'os.choose',kind}).then(res=>{
      if(res===null||res===undefined)return null;
      if(typeof res!=='object'||typeof res.token!=='string'||!Array.isArray(res.names))throw err('BAD_OS_RESULT');
      return {token:expectToken(res.token),names:expectNames(res.names)};
    });
  },
  drop(files){
    if(!Array.isArray(files)||files.length===0||files.length>500)return Promise.reject(err('BAD_DROP'));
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
        return {token:expectToken(res.value.token),names:expectNames(res.value.names)};
      }
      const code=(res&&typeof res.code==='string'&&/^[A-Z0-9_]{1,80}$/.test(res.code))?res.code:'INTERNAL_ERROR';
      throw err(code);
    },()=>{throw err('IPC_FAILED');});
  },
  media(artifactId){
    if(typeof artifactId!=='string'||!ARTIFACT_RE.test(artifactId))return Promise.reject(err('BAD_ARTIFACT_ID'));
    return callTop('media.url',{method:'media.url',artifact_id:artifactId}).then(res=>{
      if(!res||typeof res.url!=='string'||res.url.length>512)throw err('BAD_MEDIA_URL');
      let u;
      try{u=new URL(res.url);}catch{throw err('BAD_MEDIA_URL');}
      if(u.protocol!=='foley:'||u.host!=='media')throw err('BAD_MEDIA_URL');
      if(!MEDIA_URL_RE.test(res.url)||u.search||u.hash||u.username||u.password)throw err('BAD_MEDIA_URL');
      return res.url;
    });
  },
}));

void expectObject;
