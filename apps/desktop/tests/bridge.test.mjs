// Real Node tests: fake client (no controller), fake registry, fake dialog, deterministic.
// Covers method gating, schema validation, token reuse/revocation and media URL rules.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,writeFile,mkdir,realpath,rm} from 'node:fs/promises';
import {createMediaRegistry} from '../main/lib/media_registry.mjs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {createBridge,createProjectTokenStore,CHANNEL} from '../main/bridge.mjs';
import {createUiMemory} from '../main/lib/ui_memory.mjs';

async function makeWorkspace(){
  const root=await realpath(await mkdtemp(join(tmpdir(),'studio-bridge-')));
  const emptyDir=join(root,'project-empty');await mkdir(emptyDir);
  const notEmpty=join(root,'project-not-empty');await mkdir(notEmpty);await writeFile(join(notEmpty,'f'),'x');
  const file1=join(root,'take1.wav');await writeFile(file1,Buffer.from('RIFF....WAVE'));const realFile1=await realpath(file1);
  const file2=join(root,'take2.wav');await writeFile(file2,Buffer.from('RIFF....WAVE'));const realFile2=await realpath(file2);
  const target=join(root,'target');await mkdir(target);const realTarget=await realpath(target);
  return {root,emptyDir,realTarget,notEmpty,file1:realFile1,file2:realFile2};
}

function fakeContract(){
  const obj=(props,required=[],extra=false)=>({type:'object',properties:props,required,additionalProperties:extra});
  return {
    hello:{params:obj({protocol_version:{type:'integer'}},[],true),result:obj({protocol_version:{type:'integer'},epoch:{type:'string'},build:{type:'string'},features:{type:'array',items:{type:'string'}}},['protocol_version','epoch','build','features'])},
    'project.create':{params:obj({root:{type:'string'},name:{type:'string'}},['root']),result:obj({project_id:{type:'string'},name:{type:'string'}},[ 'project_id','name'])},
    'project.open':{params:obj({root:{type:'string'}},['root']),result:obj({project_id:{type:'string'},name:{type:'string'}},['project_id','name'])},
    'project.close':{params:obj({}),result:obj({})},
    'import.preview':{params:obj({paths:{type:'array',minItems:1,items:{type:'string'}},recurse:{type:'boolean'}},[ 'paths']),result:obj({items:{type:'array',items:obj({basename:{type:'string'},size_bytes:{type:'integer'}},['basename','size_bytes'])},errors:{type:'array'}},[ 'items','errors'])},
    'import.commit':{params:obj({paths:{type:'array',minItems:1,items:{type:'string'}},copy_mode:{enum:['copy']},recurse:{type:'boolean'},mutation_token:{type:'string'}},[ 'paths','copy_mode','recurse','mutation_token']),result:obj({items:{type:'array'},errors:{type:'array'}},[ 'items','errors'])},
    'tracks.list':{params:obj({}),result:obj({items:{type:'array'}},[ 'items'])},
    'editor.commit':{params:obj({assignment_id:{type:'string'},track_id:{type:'string'},start_frame:{type:'integer'},end_frame_exclusive:{type:'integer'},mutation_token:{type:'string'}},[ 'assignment_id','track_id','start_frame','end_frame_exclusive','mutation_token']),result:obj({candidate_id:{type:'string'}},['candidate_id'])},
    'media.peaks':{params:obj({artifact_id:{type:'string'}},['artifact_id']),result:obj({min:{type:'array'},max:{type:'array'},frames:{type:'integer'},rate:{type:'integer'}},[ 'min','max','frames','rate'])},
    'media.info':{params:obj({artifact_id:{type:'string'}},['artifact_id']),result:obj({artifact_id:{type:'string'},path:{type:'string'},sha256:{type:'string',pattern:'^[a-f0-9]{64}$'},size_bytes:{type:'integer'}},[ 'artifact_id','path','sha256'])},
    'export.preview':{params:obj({candidate_ids:{type:'array',minItems:1,items:{type:'string'}},target:{type:'string'},kind:{enum:['folder','zip']},mode:{enum:['full','delta']},zip_name:{type:'string'}},[ 'candidate_ids','target','kind','mode']),result:obj({preview_hash:{type:'string'},count:{type:'integer'},items:{type:'array'},blocked:{type:'array'}},[ 'preview_hash','count','items','blocked'])},
    'export.start':{params:obj({candidate_ids:{type:'array',minItems:1,items:{type:'string'}},target:{type:'string'},kind:{enum:['folder','zip']},mode:{enum:['full','delta']},zip_name:{type:'string'},preview_hash:{type:'string'},mutation_token:{type:'string'}},[ 'candidate_ids','target','kind','mode','preview_hash','mutation_token']),result:obj({run_id:{type:'string'},count:{type:'integer'},verified:{type:'boolean'},name:{type:'string'}},[ 'run_id','count','verified','name'])},
    'request.parse':{params:obj({},[],true),result:obj({},[],true)},
    'request.commit':{params:obj({},[],true),result:obj({},[],true)},
    'export.verify':{params:obj({},[],true),result:obj({},[],true)},
    'export.status':{params:obj({},[],true),result:obj({},[],true)},
    'export.recover':{params:obj({},[],true),result:obj({},[],true)},
  };
}

function makeDialogs(sink){
  return {
    async show(kind,opts){
      sink.push({kind,opts});
      const q=sink.queue;
      if(Array.isArray(q[kind]))return {canceled:false,filePaths:q[kind].slice()};
      return {canceled:false,filePaths:[q[kind]]};
    },
    async save(opts){sink.push({kind:'save',opts});return {canceled:false,filePath:opts.defaultPath};},
    async message(){return {response:0};},
  };
}

function makeBridge(ws,opts={}){
  const contract=fakeContract();
  const calls=[];
  const fakeClient={async call(method,params,timeout){
    calls.push({method,params,timeout});
    switch(method){
      case 'hello':return {protocol_version:1,epoch:'e-1',build:'test',features:[]};
      case 'project.create':return {project_id:'p-1',name:'demo'};
      case 'project.open':return {project_id:'p-1',name:'demo'};
      case 'project.close':return {};
      case 'import.preview':return {items:params.paths.map(p=>({basename:String(p).split(/[\\/]/).pop(),size_bytes:1})),errors:[]};
      case 'import.commit':return {items:[{assignment_id:'a-1',track_id:'t-1',artifact_id:'art-1',frames:10,rate:48000,basename:'take1',source_id:'s-1',channels:2}],errors:[]};
      case 'tracks.list':return {items:[]};
      case 'editor.commit':return {candidate_id:'c-1'};
      case 'media.peaks':return {min:[-0.1],max:[0.1],frames:10,rate:48000};
      case 'media.info':return opts.mediaInfo||{artifact_id:'art-1',path:ws.file1,sha256:'a'.repeat(64)};
      case 'export.preview':return {preview_hash:'ph',count:1,items:[],blocked:[]};
      case 'export.start':return {run_id:'run-1',count:1,verified:true,name:'out'};
      case 'export.verify':
      case 'export.status':return {ok:true};
      case 'export.recover':return {ok:true};
      case 'request.parse':return {source:'json',catalog_hash:'a'.repeat(64),rows:[],warnings:[]};
      case 'request.commit':return {catalog_hash:'a'.repeat(64),changed:[]};
      default:{const e=new Error('MOCK_MISSING');e.code='MOCK_MISSING';throw e;}
    }
  }};
  const registered=[];
  const revoked=[];
  const fakeRegistry={
    async register({path,sha256}){
      registered.push({path,sha256});
      const n=registered.length;
      const token=String.fromCharCode(97+(n-1)%26).repeat(64);
      return {token,url:`foley-media://asset/${token}`};
    },
    revoke(token){revoked.push(token);},
    clear(){registered.length=0;},
    async handle(){return new Response(null,{status:200});},
  };
  const sink=[];sink.push=((push)=>(entry)=>push(entry))(sink.push?.bind(sink)||(()=>{}));
  sink.queue={'create':ws.emptyDir,'open':ws.emptyDir,'files':[ws.file1],'folder':[ws.root],'target':ws.realTarget};
  const tokens=createProjectTokenStore();
  const validate=(schema,v,path)=>{
    // Tiny validator mirroring main/index.mjs subset for the fake contract.
    const fail=m=>{const e=new Error(m);e.code='SCHEMA_VIOLATION';throw e;};
    function isType(x,t){switch(t){case 'object':return x!==null&&typeof x==='object'&&!Array.isArray(x);case 'array':return Array.isArray(x);case 'string':return typeof x==='string';case 'boolean':return typeof x==='boolean';case 'integer':return typeof x==='number'&&Number.isInteger(x);default:return false;}}
    function walk(s,x,p){
      if(s.type&&!isType(x,s.type))fail(`${p} type`);
      if(s.const!==undefined&&x!==s.const)fail(`${p} const`);
      if(Array.isArray(s.enum)&&!s.enum.includes(x))fail(`${p} enum`);
      if(s.type==='object'&&x&&typeof x==='object'){
        const props=s.properties||{};
        for(const r of s.required||[])if(!Object.hasOwn(x,r))fail(`${p}.${r} required`);
        for(const k of Object.keys(x)){
          if(Object.hasOwn(props,k))walk(props[k],x[k],`${p}.${k}`);
          else if(s.additionalProperties===false)fail(`${p}.${k} additional`);
        }
      }
      if(Array.isArray(x)&&s.items){if(s.minItems!==undefined&&x.length<s.minItems)fail(`${p} minItems`);for(let i=0;i<x.length;i++)walk(s.items,x[i],`${p}[${i}]`);}
      if(typeof x==='string'&&s.pattern&&!new RegExp(s.pattern,'u').test(x))fail(`${p} pattern`);
    }
    walk(schema,v,path);
  };
  const bridgeOpts={
    client:fakeClient,tokens,compiled:contract,
    validateParams:(m,p)=>validate(contract[m].params,p,`${m}.params`),
    validateResult:(m,r)=>validate(contract[m].result,r,`${m}.result`),
    dialogs:makeDialogs({queue:sink.queue,push:v=>sink.push(v)}),
    engineRoot:'/engine',repoRoot:'/repo',uiRoot:'/ui',
  };
  if(!opts.useRealRegistry)bridgeOpts.registry=fakeRegistry;
  if(opts.registry)bridgeOpts.registry=opts.registry;
  if(opts.client)bridgeOpts.client=opts.client;
  if(opts.memory)bridgeOpts.memory=opts.memory;
  if(opts.dialogs)bridgeOpts.dialogs=opts.dialogs;
  // Real registry: main injects createRegistry(root); the bridge picks the project root.
  if(opts.useRealRegistry)bridgeOpts.createRegistry=root=>createMediaRegistry({root});
  if(opts.createRegistry)bridgeOpts.createRegistry=opts.createRegistry;
  const bridge=createBridge(bridgeOpts);
  return {bridge,tokens,calls,registered,revoked,sink,validate};
}

test('channel name is stable',()=>{assert.equal(CHANNEL,'studio:call');});

test('unknown method rejected',async()=>{
  const ws=await makeWorkspace();const {bridge}=makeBridge(ws);
  await assert.rejects(()=>bridge.dispatch({method:'os.execute',params:{}}),e=>e.code==='UNKNOWN_METHOD');
});

test('choose create only succeeds on empty directory',async()=>{
  const ws=await makeWorkspace();const {bridge,sink}=makeBridge(ws);sink.queue['create']=ws.emptyDir;
  const res=await bridge.dispatch({method:'os.choose',kind:'create'});
  assert.ok(res&&/^[a-f0-9]{64}$/.test(res.token));
  assert.deepEqual(res.names,[ws.emptyDir.split(sepFor()).pop()]);
});
function sepFor(){return process.platform==='win32'?'\\':'/';}

test('create rejects non-empty directory',async()=>{
  const ws=await makeWorkspace();const {bridge,sink}=makeBridge(ws);sink.queue['create']=ws.notEmpty;
  await assert.rejects(()=>bridge.dispatch({method:'os.choose',kind:'create'}),e=>e.code==='DIALOG_DIR_NOT_EMPTY');
});

test('project.create resolves token to absolute root and clears tokens on open',async()=>{
  const ws=await makeWorkspace();const {bridge,tokens,calls}=makeBridge(ws);
  const chosen=await bridge.dispatch({method:'os.choose',kind:'create'});
  const out=await bridge.dispatch({method:'project.create',params:{path_token:chosen.token}});
  assert.equal(out.project_id,'p-1');
  assert.ok(calls.find(c=>c.method==='project.create').params.root.endsWith('project-empty'));
  // Tokens issued for previous (none) and this create must be revoked.
  assert.equal(tokens.size(),0);
});

test('preview/start reuse: same target token, project switch revokes it',async()=>{
  const ws=await makeWorkspace();const {bridge,tokens,sink}=makeBridge(ws);
  const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
  await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
  const target=await bridge.dispatch({method:'os.choose',kind:'target'});
  const fakeHash='a'.repeat(64);
  const pc1=await bridge.dispatch({method:'export.preview',params:{candidate_ids:['c-1'],target_token:target.token,kind:'folder',mode:'full'}});
  assert.equal(pc1.preview_hash,'ph');
  const start=await bridge.dispatch({method:'export.start',params:{candidate_ids:['c-1'],target_token:target.token,kind:'folder',mode:'full',preview_hash:pc1.preview_hash,mutation_token:fakeHash}});
  assert.equal(start.run_id,'run-1');
  // Target token still valid after successful preview+start.
  assert.ok(tokens.resolve('target',target.token).paths.includes(sink.queue['target']));
  // Project switch invalidates it.
  const po=await bridge.dispatch({method:'os.choose',kind:'open'});
  await bridge.dispatch({method:'project.open',params:{path_token:po.token}});
  assert.throws(()=>tokens.resolve('target',target.token),e=>e.code==='BAD_TOKEN');
});

test('long-running export calls use the extended bounded timeout',async()=>{
  const ws=await makeWorkspace();const {bridge,calls,sink}=makeBridge(ws);
  const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
  await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
  const target=await bridge.dispatch({method:'os.choose',kind:'target'});
  await bridge.dispatch({method:'export.preview',params:{candidate_ids:['c-1'],target_token:target.token,kind:'folder',mode:'full'}});
  const preview=calls.filter(c=>c.method==='export.preview').pop();
  assert.ok(preview.timeout>120000&&preview.timeout<=15*60*1000,`timeout=${preview.timeout}`);
  await bridge.dispatch({method:'export.start',params:{candidate_ids:['c-1'],target_token:target.token,kind:'folder',mode:'full',preview_hash:'ph',mutation_token:'c'.repeat(64)}});
  const start=calls.filter(c=>c.method==='export.start').pop();
  assert.ok(start.timeout>120000&&start.timeout<=15*60*1000,`timeout=${start.timeout}`);
  await bridge.dispatch({method:'tracks.list',params:{}});
  const short=calls.filter(c=>c.method==='tracks.list').pop();
  assert.equal(short.timeout,120000);
});

test('zip export sends target directory and zip_name separately',async()=>{
  const ws=await makeWorkspace();const {bridge,sink,calls}=makeBridge(ws);
  const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
  await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
  const target=await bridge.dispatch({method:'os.choose',kind:'target'});
  await bridge.dispatch({method:'export.preview',params:{
    candidate_ids:['c-1'],target_token:target.token,kind:'zip',mode:'full',zip_name:'Mein Export.zip'}});
  const sentPreview=calls.filter(c=>c.method==='export.preview').pop().params;
  assert.equal(sentPreview.target,sink.queue['target']);
  assert.equal(sentPreview.zip_name,'Mein Export.zip');
  assert.ok(!Object.hasOwn(sentPreview,'target_token'));
  await bridge.dispatch({method:'export.start',params:{
    candidate_ids:['c-1'],target_token:target.token,kind:'zip',mode:'full',
    zip_name:'Mein Export.zip',preview_hash:'ph',mutation_token:'b'.repeat(64)}});
  const sentStart=calls.filter(c=>c.method==='export.start').pop().params;
  assert.equal(sentStart.target,sink.queue['target']);
  assert.equal(sentStart.zip_name,'Mein Export.zip');
  await assert.rejects(()=>bridge.dispatch({method:'export.preview',params:{
    candidate_ids:['c-1'],target_token:target.token,kind:'zip',mode:'full',zip_name:'../evil.zip'}}),
  e=>e.code==='BAD_PARAMS');
  await assert.rejects(()=>bridge.dispatch({method:'export.preview',params:{
    candidate_ids:['c-1'],target_token:target.token,kind:'zip',mode:'full',zip_name:'evil.txt'}}),
  e=>e.code==='BAD_PARAMS');
});

test('markdown is converted to the AST input for parse and commit',async()=>{
  const ws=await makeWorkspace();const {bridge,calls}=makeBridge(ws);
  const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
  await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
  const markdown='| id | filename |\n| --- | --- |\n| PK2 | hit.wav |';
  await bridge.dispatch({method:'request.parse',params:{markdown}});
  const parsed=calls.filter(c=>c.method==='request.parse').pop().params;
  assert.equal(parsed.markdown,undefined);
  assert.equal(parsed.input?.kind,'requests');
  await bridge.dispatch({method:'request.commit',params:{markdown,expected_catalog_hash:'a'.repeat(64),mutation_token:'t-1'}});
  const committed=calls.filter(c=>c.method==='request.commit').pop().params;
  assert.equal(committed.markdown,undefined);
  assert.equal(committed.input?.kind,'requests');
});

test('import.preview substitutes paths from token, refuses arbitrary path',async()=>{
  const ws=await makeWorkspace();const {bridge,tokens,calls}=makeBridge(ws);
  const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
  await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
  const picked=await bridge.dispatch({method:'os.choose',kind:'files'});
  assert.equal(picked.names.length,1);
  const out=await bridge.dispatch({method:'import.preview',params:{path_token:picked.token,recurse:false}});
  assert.equal(out.items.length,1);
  assert.deepEqual(out.errors,[]);
  const sent=calls.find(c=>c.method==='import.preview').params;
  assert.ok(Array.isArray(sent.paths)&&sent.paths.length===1);
  assert.ok(!Object.hasOwn(sent,'path_token'));
  await assert.rejects(()=>bridge.dispatch({method:'import.preview',params:{paths:[ws.file2],recurse:false}}),e=>e.code==='PARAMS_FORBIDDEN'||e.code==='BAD_PARAMS');
  assert.ok(tokens.size()>=1);
});

test('folder preview with more than 16 folders chunks without commit paging',async()=>{
  const ws=await makeWorkspace();const {bridge,calls,sink}=makeBridge(ws);
  const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
  await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
  const dirs=[];
  for(let i=0;i<17;i++){const dir=join(ws.root,`bulk-folder-${i}`);await mkdir(dir);await writeFile(join(dir,`take${i}.wav`),'x');await writeFile(join(dir,'readme.txt'),'x');dirs.push(dir);}
  sink.queue['folder']=dirs;
  const picked=await bridge.dispatch({method:'os.choose',kind:'folder'});
  assert.equal(picked.names.length,17);
  const out=await bridge.dispatch({method:'import.preview',params:{
    path_token:picked.token,kind:'folder',recurse:true}});
  assert.equal(out.items.length,17);
  assert.deepEqual(new Set(out.errors.map(e=>e.code)),new Set(['UNSUPPORTED_SOURCE_FORMAT']));
  assert.deepEqual(out.items.map(i=>i.ref),Array.from({length:17},(_,i)=>i));
  const previewCalls=calls.filter(c=>c.method==='import.preview');
  assert.equal(previewCalls.length,2);
  assert.deepEqual(previewCalls.map(c=>c.params.paths.length),[16,1]);
  for(const c of previewCalls){
    assert.equal(Object.hasOwn(c.params,'file_limit'),false);
    assert.equal(Object.hasOwn(c.params,'file_offset'),false);
    assert.equal(Object.hasOwn(c.params,'listing_id'),false);
    assert.equal(c.params.recurse,false);
  }
});

test('commit imports exactly the previewed list with per-file streams',async()=>{
  const ws=await makeWorkspace();const {bridge,calls,sink}=makeBridge(ws);
  const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
  await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
  const dir=join(ws.root,'two');await mkdir(dir);
  for(const n of ['a.wav','b.wav'])await writeFile(join(dir,n),'x');
  sink.queue['folder']=[dir];
  const picked=await bridge.dispatch({method:'os.choose',kind:'folder'});
  const params={path_token:picked.token,kind:'folder',recurse:true};
  await bridge.dispatch({method:'import.preview',params});
  await writeFile(join(dir,'aa-late.wav'),'x');
  const commit={...params,copy_mode:'copy',mutation_token:'m'};
  await assert.rejects(()=>bridge.dispatch({method:'import.commit',params:{...commit,streams:{x:1}}}),e=>e.code==='BAD_STREAM_INDEX');
  await assert.rejects(()=>bridge.dispatch({method:'import.commit',params:{...commit,stream_index:1}}),e=>e.code==='PARAMS_FORBIDDEN');
  await bridge.dispatch({method:'import.commit',params:commit});
  const sent=calls.filter(c=>c.method==='import.commit');
  assert.deepEqual(sent.map(c=>c.params.paths),[[join(dir,'a.wav'),join(dir,'b.wav')]]);
  assert.equal(await bridge.dispatch({method:'os.import_progress'}),null);
});

test('dropped folder and mixed selections import as folder',async()=>{
  const ws=await makeWorkspace();const {bridge,tokens}=makeBridge(ws);
  const out=await bridge.dispatch({method:'os.drop',paths:[ws.notEmpty,ws.file1]});
  assert.equal(out.kind,'folder');
  assert.deepEqual(tokens.resolve('folder',out.token).paths,[ws.notEmpty,ws.file1]);
  assert.equal((await bridge.dispatch({method:'os.drop',paths:[ws.file1]})).kind,'files');
});

test('recent projects and export target come back as tokens, never as writable paths',async()=>{
  const ws=await makeWorkspace();
  const memory=createUiMemory(join(ws.root,'mem','ui.json'));
  const first=makeBridge(ws,{memory});
  const pc=await first.bridge.dispatch({method:'os.choose',kind:'create'});
  await first.bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
  assert.equal(await first.bridge.dispatch({method:'os.export_memory'}),null);
  const target=await first.bridge.dispatch({method:'os.choose',kind:'target'});
  await first.bridge.dispatch({method:'export.start',params:{candidate_ids:['c-1'],target_token:target.token,kind:'folder',mode:'full',preview_hash:'ph',mutation_token:'t'}});

  const again=makeBridge(ws,{memory:createUiMemory(join(ws.root,'mem','ui.json'))});
  const [recent]=await again.bridge.dispatch({method:'os.recent'});
  assert.equal(recent.name,'demo');
  assert.equal(recent.folder,ws.emptyDir);
  await assert.rejects(()=>again.bridge.dispatch({method:'os.recent.open',id:'f'.repeat(64)}),e=>e.code==='PROJECT_MISSING');
  const open=await again.bridge.dispatch({method:'os.recent.open',id:recent.id});
  await again.bridge.dispatch({method:'project.open',params:{path_token:open.token}});
  const back=await again.bridge.dispatch({method:'os.export_memory'});
  assert.equal(back.kind,'folder');
  assert.equal(back.work,null);
  assert.deepEqual(again.tokens.resolve('target',back.target.token).paths,[ws.realTarget]);
  await again.bridge.dispatch({method:'os.choose',kind:'target'});
  assert.equal(again.sink.at(-1).opts.defaultPath,ws.realTarget);
  await rm(ws.realTarget,{recursive:true});
  assert.equal(await again.bridge.dispatch({method:'os.export_memory'}),null);
  assert.deepEqual(await again.bridge.dispatch({method:'os.recent.forget',id:recent.id}),[]);
});

test('media.info is asked once per unchanged file',async()=>{
  const ws=await makeWorkspace();
  const mediaInfo={artifact_id:'art-1',path:'',sha256:'a'.repeat(64),size_bytes:4};
  const {bridge,calls}=makeBridge(ws,{useRealRegistry:true,mediaInfo});
  const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
  await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
  mediaInfo.path=join(ws.emptyDir,'long.wav');await writeFile(mediaInfo.path,'RIFF');
  const asked=()=>calls.filter(c=>c.method==='media.info').length;
  const {url}=await bridge.dispatch({method:'media.url',artifact_id:'art-1'});
  await bridge.dispatch({method:'media.url',artifact_id:'art-1'});
  assert.equal(asked(),1);
  assert.equal((await bridge.handleMedia(new Request(url))).status,404);
  await writeFile(mediaInfo.path,'RIFFX');
  await assert.rejects(()=>bridge.dispatch({method:'media.url',artifact_id:'art-1'}),e=>e.code==='MEDIA_CHANGED');
  assert.equal(asked(),2);
  bridge.close();
});

test('drop resolves trusted absolute paths only',async()=>{
  const ws=await makeWorkspace();const {bridge}=makeBridge(ws);
  const out=await bridge.dispatch({method:'os.drop',paths:[ws.file1,ws.file2]});
  assert.equal(out.names.length,2);
});

test('media URL: single flight, revoked on switch, rejects unknown fields',async()=>{
  const ws=await makeWorkspace();const {bridge,registered,revoked}=makeBridge(ws);
  const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
  await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
  // Synthetic descriptor must resolve INSIDE the opened project root; create the file after open.
  const mediaPath=join(ws.emptyDir,'art-1.wav');
  await writeFile(mediaPath,Buffer.from('RIFF....WAVE'));
  const realMediaPath=await realpath(mediaPath);
  ws.file1=realMediaPath;
  const out=await bridge.dispatch({method:'media.url',artifact_id:'art-1'});
  assert.ok(out&&typeof out.url==='string');
  assert.match(out.url,/^foley:\/\/media\/asset\/[a-f0-9]{64}$/);
  assert.ok(realMediaPath.endsWith('art-1.wav'));
  assert.equal(registered.length,1);
  assert.equal(registered[0].sha256,'a'.repeat(64));
  assert.equal(registered[0].path,realMediaPath);
  // Second call revokes previous token.
  const out2=await bridge.dispatch({method:'media.url',artifact_id:'art-1'});
  assert.match(out2.url,/^foley:\/\/media\/asset\/[a-f0-9]{64}$/);
  assert.notEqual(out2.url,out.url);
  assert.equal(revoked.length,1);
  await assert.rejects(()=>bridge.dispatch({method:'media.url',artifact_id:'..'}),e=>e.code==='BAD_PARAMS');
});

test('media info mismatch (wrong artifact_id) rejected',async()=>{
  const ws=await makeWorkspace();
  const {bridge}=makeBridge(ws,{mediaInfo:{artifact_id:'art-2',path:ws.file1,sha256:'a'.repeat(64)}});
  const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
  await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
  await assert.rejects(()=>bridge.dispatch({method:'media.url',artifact_id:'art-1'}),e=>e.code==='BAD_RESULT');
});

test('media info invalid descriptor (bad sha256) rejected',async()=>{
  const ws=await makeWorkspace();
  const {bridge}=makeBridge(ws,{mediaInfo:{artifact_id:'art-1',path:ws.file1,sha256:'not-a-hash'}});
  const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
  await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
  await assert.rejects(()=>bridge.dispatch({method:'media.url',artifact_id:'art-1'}),e=>e.code==='SCHEMA_VIOLATION'||e.code==='BAD_RESULT');
});

test('media path outside opened project root rejected',async()=>{
  const ws=await makeWorkspace();
  const {bridge}=makeBridge(ws,{mediaInfo:{artifact_id:'art-1',path:ws.file1,sha256:'a'.repeat(64)}});
  const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
  await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
  await assert.rejects(()=>bridge.dispatch({method:'media.url',artifact_id:'art-1'}),e=>e.code==='BAD_RESULT');
});

test('raw root rejected by schema gate (no path passthrough)',async()=>{
  const ws=await makeWorkspace();const {bridge}=makeBridge(ws);
  const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
  await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
  await assert.rejects(()=>bridge.dispatch({method:'project.create',params:{root:ws.emptyDir}}),e=>e.code==='PARAMS_FORBIDDEN'||e.code==='BAD_PARAMS');
});

test('schema failure is surfaced, not silently accepted',async()=>{
  const ws=await makeWorkspace();const {bridge,validate}=makeBridge(ws);
  const contract=fakeContract();
  assert.throws(()=>validate(contract['project.create'].result,{name:'x'},'project.create.result'),e=>e.code==='SCHEMA_VIOLATION');
  const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
  assert.ok(pc);
});

test('no project: methods that need one are denied',async()=>{
  const ws=await makeWorkspace();const {bridge}=makeBridge(ws);
  await assert.rejects(()=>bridge.dispatch({method:'tracks.list',params:{}}),e=>e.code==='NO_PROJECT');
});

test('freeze blocks subsequent calls including media',async()=>{
  const ws=await makeWorkspace();const {bridge}=makeBridge(ws);
  bridge.freeze('CONTROLLER_UNAVAILABLE');
  await assert.rejects(()=>bridge.dispatch({method:'hello',params:{protocol_version:1}}),e=>e.code==='CONTROLLER_UNAVAILABLE');
});

import {createHash} from 'node:crypto';
function sha256Hex(buf){return createHash('sha256').update(buf).digest('hex');}

test('real registry: media.url + handleMedia 206 partial content and revoke on project.close',async()=>{
  const ws=await makeWorkspace();
  // Mutable descriptor; filled after we know the synthetic file inside the project root.
  const mediaInfo={artifact_id:'art-1',path:'',sha256:''};
  const {bridge}=makeBridge(ws,{useRealRegistry:true,mediaInfo});
  const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
  await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
  const payload=Buffer.concat([Buffer.from('RIFF'),Buffer.alloc(2048,1),Buffer.from('WAVE')]);
  const mediaPath=join(ws.emptyDir,'real.wav');
  await writeFile(mediaPath,payload);
  const realMediaPath=await realpath(mediaPath);
  ws.file1=realMediaPath;
  mediaInfo.path=realMediaPath;
  mediaInfo.sha256=sha256Hex(payload);
  const {url}=await bridge.dispatch({method:'media.url',artifact_id:'art-1'});
  assert.match(url,/^foley:\/\/media\/asset\/[a-f0-9]{64}$/);
  const res=await bridge.handleMedia(new Request(url,{headers:{range:'bytes=0-3'}}));
  assert.equal(res.status,206);
  assert.equal(res.headers.get('accept-ranges'),'bytes');
  assert.equal(res.headers.get('content-range'),`bytes 0-3/${payload.length}`);
  const body=Buffer.from(await res.arrayBuffer());
  assert.equal(body.length,4);
  assert.equal(body.toString('utf8'),'RIFF');
  await bridge.dispatch({method:'project.close',params:{}});
  const after=await bridge.handleMedia(new Request(url,{headers:{range:'bytes=0-3'}}));
  assert.equal(after.status,404);
  bridge.close();
});

test('os.choose selects a folder and rejects unknown kinds',async()=>{
  const ws=await makeWorkspace();const {bridge,tokens}=makeBridge(ws);
  const folder=await bridge.dispatch({method:'os.choose',kind:'folder'});
  assert.match(folder.token,/^[a-f0-9]{64}$/);
  assert.equal(folder.names.length,1);
  assert.ok(tokens.resolve('folder',folder.token).paths.includes(ws.root));
  await assert.rejects(()=>bridge.dispatch({method:'os.choose',kind:'bogus'}),
    e=>e.code==='DIALOG_KIND');
});

test('markdown parse errors map to stable bridge codes',async()=>{
  const ws=await makeWorkspace();const {bridge}=makeBridge(ws);
  const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
  await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
  const parse=markdown=>bridge.dispatch({method:'request.parse',params:{markdown}});
  await assert.rejects(()=>parse('plain prose'),e=>e.code==='NO_SUPPORTED_REQUESTS');
  await assert.rejects(()=>parse(''),e=>e.code==='BAD_PARAMS');
  await assert.rejects(()=>parse('x'.repeat(900*1024+1)),e=>e.code==='MARKDOWN_TOO_LARGE');
});

test('export.verify/status rewrite target and work tokens',async()=>{
  const ws=await makeWorkspace();const {bridge,calls,sink}=makeBridge(ws);
  const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
  await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
  const target=await bridge.dispatch({method:'os.choose',kind:'target'});
  sink.queue['target']=ws.emptyDir;
  const work=await bridge.dispatch({method:'os.choose',kind:'target'});
  await bridge.dispatch({method:'export.verify',params:{target_token:target.token,kind:'folder'}});
  let sent=calls.filter(c=>c.method==='export.verify').pop().params;
  assert.equal(sent.path,ws.realTarget);
  assert.ok(!Object.hasOwn(sent,'target'));
  assert.ok(!Object.hasOwn(sent,'kind'));
  // Ohne Namen gilt der juengste Export im Ziel, mit Namen genau dieser.
  const runs=['foley-export-20260101T000000Z-aaaaaaaa','foley-export-20260201T000000Z-bbbbbbbb'];
  for(const run of runs)await mkdir(join(ws.realTarget,run));
  const newest=await bridge.dispatch({method:'export.verify',params:{target_token:target.token,kind:'folder'}});
  assert.equal(newest.checked,runs[1]);
  await bridge.dispatch({method:'export.verify',params:{target_token:target.token,kind:'folder',run_name:runs[0]}});
  sent=calls.filter(c=>c.method==='export.verify').pop().params;
  assert.deepEqual(sent,{path:join(ws.realTarget,runs[0])});
  await assert.rejects(()=>bridge.dispatch({method:'export.verify',params:{target_token:target.token,kind:'folder',run_name:'..'}}),e=>e.code==='BAD_PARAMS');
  await bridge.dispatch({method:'export.verify',params:{
    target_token:target.token,kind:'zip',zip_name:'out.zip'}});
  sent=calls.filter(c=>c.method==='export.verify').pop().params;
  assert.equal(sent.path,join(ws.realTarget,'out.zip'));
  await bridge.dispatch({method:'export.status',params:{
    target_token:target.token,work_token:work.token,kind:'folder'}});
  sent=calls.filter(c=>c.method==='export.status').pop().params;
  assert.equal(sent.target,ws.realTarget);
  assert.equal(sent.work_root,ws.emptyDir);
  assert.ok(!Object.hasOwn(sent,'target_token'));
  assert.ok(!Object.hasOwn(sent,'work_token'));
});

test('media registry errors map to stable bridge codes',async()=>{
  const ws=await makeWorkspace();
  const mediaInfo={artifact_id:'art-1',path:'',sha256:''};
  let thrown='MEDIA_HASH_MISMATCH';
  const custom={register(){const e=new Error(thrown);e.code=thrown;throw e;},
    revoke(){},clear(){},async handle(){return new Response(null,{status:404});}};
  const {bridge}=makeBridge(ws,{registry:custom,mediaInfo});
  const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
  await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
  const path=join(ws.emptyDir,'clip.wav');
  await writeFile(path,Buffer.from('RIFF....WAVE'));
  mediaInfo.path=await realpath(path);
  mediaInfo.sha256='b'.repeat(64);
  for(const [message,code] of [
    ['UNSAFE_MEDIA_PATH','MEDIA_PATH_REJECTED'],['UNSAFE_MEDIA_FILE','MEDIA_PATH_REJECTED'],
    ['BAD_MEDIA_DESCRIPTOR','BAD_RESULT'],['MEDIA_HASH_MISMATCH','MEDIA_CHANGED'],
    ['MEDIA_CHANGED','MEDIA_CHANGED'],['MEDIA_CHANGED_OR_LIMIT','MEDIA_CHANGED'],
    ['MEDIA_TOKEN_LIMIT','MEDIA_BUSY'],['BAD_REGISTRY_CONFIG','MEDIA_REJECTED'],
    ['BAD_ROOT','MEDIA_REJECTED'],['SOMETHING_ELSE','MEDIA_REJECTED'],
  ]){
    thrown=message;
    await assert.rejects(()=>bridge.dispatch({method:'media.url',artifact_id:'art-1'}),
      e=>e.code===code,message);
  }
});

test('token store validates inputs, resolves and expires',async()=>{
  const ws=await makeWorkspace();
  const store=createProjectTokenStore();
  const ok=store.mint('files',[ws.file1],['take1.wav']);
  assert.equal(store.size(),1);
  assert.deepEqual(store.resolve('files',ok.token),{paths:[ws.file1],names:['take1.wav']});
  assert.throws(()=>store.mint('bogus',[ws.file1],['x']),e=>e.code==='DIALOG_KIND');
  for(const paths of ['x',[],[...Array(501)].map(()=>ws.file1),[1],['relative'],['C:\\a\0b']]){
    assert.throws(()=>store.mint('files',paths,Array.isArray(paths)?paths.map(()=> 'x'):[]),e=>e.code===('DIALOG_PATHS')||e.code==='DIALOG_PATH');
  }
  assert.throws(()=>store.mint('files',[ws.file1],'x'),e=>e.code==='DIALOG_NAMES');
  assert.throws(()=>store.mint('files',[ws.file1],[]),e=>e.code==='DIALOG_NAMES');
  for(const names of [['' ],['.'],['..'],['a/b'],['a\\b'],['a\0b'],['x'.repeat(512)]]){
    const paths=names.map(()=>ws.file1);
    assert.throws(()=>store.mint('files',paths,names),e=>e.code==='DIALOG_NAMES');
  }
  assert.throws(()=>store.resolve('bogus',ok.token),e=>e.code==='DIALOG_KIND');
  assert.throws(()=>store.resolve('files','short'),e=>e.code==='BAD_TOKEN');
  assert.throws(()=>store.resolve('folder',ok.token),e=>e.code==='BAD_TOKEN');
  store.revokeAll();
  assert.equal(store.size(),0);
  const realNow=Date.now;
  try{
    Date.now=()=>0;
    const old=store.mint('files',[ws.file1],['take1.wav']);
    Date.now=()=>60*60*1000+1;
    assert.throws(()=>store.resolve('files',old.token),e=>e.code==='BAD_TOKEN');
  }finally{Date.now=realNow;}
});

test('bridge option validation rejects incomplete wiring',async()=>{
  const client={call:async()=>{}};
  const dialogs={show:async()=>({canceled:true,filePaths:[]}),save:async()=>({})};
  const validators={validateParams(){},validateResult(){}};
  const compiled={};
  const registry={register(){},handle(){},revoke(){},clear(){}};
  assert.throws(()=>createBridge({}),e=>e.message==='BRIDGE_NO_CLIENT');
  assert.throws(()=>createBridge({client}),e=>e.message==='BRIDGE_NO_DIALOGS');
  assert.throws(()=>createBridge({client,dialogs}),e=>e.message==='BRIDGE_NO_VALIDATOR');
  assert.throws(()=>createBridge({client,dialogs,...validators}),
    e=>e.message==='BRIDGE_NO_CONTRACT');
  assert.throws(()=>createBridge({client,dialogs,...validators,compiled}),
    e=>e.message==='BRIDGE_NO_REGISTRY');
  assert.ok(createBridge({client,dialogs,...validators,compiled,registry}));
});

test('choose returns null for cancel/invalid dialog results and rejects bad dialogs',async()=>{
  const ws=await makeWorkspace();
  const canceled={show:async()=>({canceled:true,filePaths:[]}),save:async()=>({})};
  const {bridge}=makeBridge(ws,{dialogs:canceled});
  for(const kind of ['create','open','files','folder','target']){
    assert.equal(await bridge.dispatch({method:'os.choose',kind}),null);
  }
  const invalid={show:async()=>({canceled:false,filePaths:[]}),save:async()=>({})};
  const {bridge:bad}=makeBridge(ws,{dialogs:invalid});
  for(const kind of ['create','open','files','folder','target']){
    assert.equal(await bad.dispatch({method:'os.choose',kind}),null);
  }
  const responses={};
  const custom={show:async(kind)=>({canceled:false,filePaths:responses[kind]}),save:async()=>({})};
  const {bridge:b2}=makeBridge(ws,{dialogs:custom});
  for(const kind of ['files','folder']) responses[kind]=[...Array(501)].map(()=>ws.file1);
  await assert.rejects(()=>b2.dispatch({method:'os.choose',kind:'files'}),e=>e.code==='DIALOG_TOO_MANY');
  await assert.rejects(()=>b2.dispatch({method:'os.choose',kind:'folder'}),e=>e.code==='DIALOG_TOO_MANY');
  responses.create=[ws.file1];
  await assert.rejects(()=>b2.dispatch({method:'os.choose',kind:'create'}),e=>e.code==='DIALOG_NOT_DIR');
  responses.create=[join(ws.root,'missing-dir')];
  await assert.rejects(()=>b2.dispatch({method:'os.choose',kind:'create'}),e=>e.code==='DIALOG_PATH');
  responses.create=[ws.notEmpty];
  await assert.rejects(()=>b2.dispatch({method:'os.choose',kind:'create'}),e=>e.code==='DIALOG_DIR_NOT_EMPTY');
  responses.create=[`${ws.emptyDir}/.`];
  await assert.rejects(()=>b2.dispatch({method:'os.choose',kind:'create'}),e=>e.code==='DIALOG_REPARSE');
  responses.create=['relative'];
  await assert.rejects(()=>b2.dispatch({method:'os.choose',kind:'create'}),e=>e.code==='DIALOG_PATH');
  const empty=join(ws.root,'empty.wav');await writeFile(empty,'');
  responses.files=[empty];
  await assert.rejects(()=>b2.dispatch({method:'os.choose',kind:'files'}),e=>e.code==='DIALOG_EMPTY_FILE');
  responses.files=[ws.root];
  await assert.rejects(()=>b2.dispatch({method:'os.choose',kind:'files'}),e=>e.code==='DIALOG_NOT_FILE');
  responses.files=['relative.wav'];
  await assert.rejects(()=>b2.dispatch({method:'os.choose',kind:'files'}),e=>e.code==='DIALOG_PATH');
  responses.folder=[ws.root];
  assert.match((await b2.dispatch({method:'os.choose',kind:'folder'})).token,/^[a-f0-9]{64}$/);
  responses.target=[ws.file1];
  await assert.rejects(()=>b2.dispatch({method:'os.choose',kind:'target'}),e=>e.code==='DIALOG_NOT_DIR');
});

test('drop and dispatch payload validation paths',async()=>{
  const ws=await makeWorkspace();
  const {bridge}=makeBridge(ws);
  await assert.rejects(()=>bridge.dispatch({method:'os.drop',paths:'x'}),e=>e.code==='BAD_PAYLOAD');
  await assert.rejects(()=>bridge.dispatch({method:'os.drop',paths:[]}),e=>e.code==='DROP_INVALID');
  await assert.rejects(()=>bridge.dispatch({method:'os.drop',paths:[...Array(501)].map(()=>ws.file1)}),e=>e.code==='TOO_MANY_FILES');
  await assert.rejects(()=>bridge.dispatch({method:'os.drop',paths:['relative.wav']}),e=>e.code==='DROP_INVALID_PATH');
  await assert.rejects(()=>bridge.dispatch({method:'os.drop',paths:[ws.file1+'\0']}),e=>e.code==='DROP_INVALID_PATH');
  await assert.rejects(()=>bridge.dispatch({method:'os.drop',paths:[join(ws.root,'missing.wav')]}),e=>e.code==='DIALOG_PATH');
  const ok=await bridge.dispatch({method:'os.drop',paths:[ws.file1]});
  assert.equal(ok.names.length,1);
  for(const payload of [null,[],42,{method:1}]){
    await assert.rejects(()=>bridge.dispatch(payload),e=>e.code==='BAD_PAYLOAD');
  }
  await assert.rejects(()=>bridge.dispatch({method:'tracks.list',params:{}}),e=>e.code==='NO_PROJECT');
  await assert.rejects(()=>bridge.dispatch({method:'project.create',params:{}}),e=>e.code==='BAD_PARAMS');
  await assert.rejects(()=>bridge.dispatch({method:'project.open',params:{}}),e=>e.code==='BAD_PARAMS');
});

test('controller client errors map to stable bridge codes',async()=>{
  const ws=await makeWorkspace();
  const cases=[
    [Object.assign(new Error('slow'),{code:'TIMEOUT'}),'STATUS_UNKNOWN'],
    [Object.assign(new Error('down'),{code:'CONTROLLER_UNAVAILABLE'}),'CONTROLLER_UNAVAILABLE'],
    [Object.assign(new Error('denied'),{code:'E_DENIED'}),'E_DENIED'],
    [new Error('plain'),'CONTROLLER_UNAVAILABLE'],
  ];
  for(const [failure,expected] of cases){
    const {bridge}=makeBridge(ws,{client:{async call(){throw failure;}}});
    await assert.rejects(()=>bridge.dispatch({method:'hello',params:{}}),e=>e.code===expected);
  }
});

test('invalid freshly created registry is rejected',async()=>{
  const ws=await makeWorkspace();
  const {bridge}=makeBridge(ws,{useRealRegistry:true,createRegistry:async()=>({})});
  const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
  await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
  await assert.rejects(()=>bridge.ensureRegistry(),e=>e.code==='BAD_RESULT');
});

test('invalid project result is rejected after client call',async()=>{
  const ws=await makeWorkspace();
  const tokens=createProjectTokenStore();
  const token=tokens.mint('create',[ws.emptyDir],['project-empty']);
  const client={async call(){return {};}};
  const dialogs={async show(){return {canceled:true,filePaths:[]};},async save(){return {};}};
  const registry={register(){},handle(){},revoke(){},clear(){}};
  const bridge=createBridge({client,tokens,compiled:{'project.create':{}},
    validateParams(){},validateResult(){},dialogs,registry});
  await assert.rejects(
    ()=>bridge.dispatch({method:'project.create',params:{path_token:token.token}}),
    e=>e.code==='BAD_RESULT');
});

test('media registration detects session loss and restores/cleans token',async()=>{
  const ws=await makeWorkspace();
  let bridge;
  const registry={
    async register(){bridge.resetRenderer();return {token:'a'.repeat(64),url:`foley-media://asset/${'a'.repeat(64)}`};},
    revoke(){},clear(){},async handle(){return new Response(null,{status:200});},
  };
  ({bridge}=makeBridge(ws,{registry}));
  const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
  await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
  const mediaPath=join(ws.emptyDir,'art-1.wav');
  await writeFile(mediaPath,Buffer.from('RIFF....WAVE'));
  ws.file1=await realpath(mediaPath);
  await assert.rejects(()=>bridge.dispatch({method:'media.url',artifact_id:'art-1'}),
    e=>e.code==='MEDIA_REJECTED');
});

test('media plain registry failure escapes without synthesized code',async()=>{
  const ws=await makeWorkspace();
  const {bridge}=makeBridge(ws,{useRealRegistry:true,
    createRegistry:async()=>{throw new Error('plain-registry');}});
  const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
  await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
  const mediaPath=join(ws.emptyDir,'art-1.wav');
  await writeFile(mediaPath,Buffer.from('RIFF....WAVE'));
  ws.file1=await realpath(mediaPath);
  await assert.rejects(()=>bridge.dispatch({method:'media.url',artifact_id:'art-1'}),
    /plain-registry/);
});

test('bridge parses params, gates compiled methods and honors close',async()=>{
  const ws=await makeWorkspace();const {bridge}=makeBridge(ws);
  assert.equal((await bridge.dispatch({method:'hello'})).protocol_version,1);
  for(const params of ['x',[],new Date(),Object.create({x:1})]){
    await assert.rejects(()=>bridge.dispatch({method:'hello',params}),e=>e.code==='BAD_PARAMS');
  }
  await assert.rejects(()=>bridge.dispatch({method:'hello',params:{path:'x'}}),e=>e.code==='PARAMS_FORBIDDEN');
  await assert.rejects(()=>bridge.dispatch({method:'settings.set',params:{}}),e=>e.code==='UNKNOWN_METHOD');
  await bridge.dispatch({method:'hello',params:null});
  bridge.close();
  await assert.rejects(()=>bridge.dispatch({method:'hello'}),e=>e.code==='CONTROLLER_UNAVAILABLE');
});

test('handleMedia rejects malformed requests and registry failures',async()=>{
  const ws=await makeWorkspace();const token='a'.repeat(64);
  const registry={async register(){return {token,url:`foley-media://asset/${token}`};},
    revoke(){},clear(){},async handle(){throw new Error('handler');}};
  const {bridge}=makeBridge(ws,{registry});
  for(const request of [null,{}, {url:1}]){
    assert.equal((await bridge.handleMedia(request)).status,404);
  }
  const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
  await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
  const mediaPath=join(ws.emptyDir,'art-1.wav');await writeFile(mediaPath,Buffer.from('RIFF....WAVE'));
  ws.file1=await realpath(mediaPath);
  const info=await bridge.dispatch({method:'media.url',artifact_id:'art-1'});
  assert.equal((await bridge.handleMedia(new Request(`foley://media/asset/${'b'.repeat(64)}`))).status,404);
  assert.equal((await bridge.handleMedia({url:'foley://bad'})).status,404);
  assert.equal((await bridge.handleMedia({url:info.url + 'x'.repeat(600)})).status,404);
  assert.equal((await bridge.handleMedia({url:info.url,method:'BAD METHOD'})).status,404);
  assert.equal((await bridge.handleMedia(new Request(info.url))).status,404);
});

test('media dispatch validates paths and serializes in-flight calls',async()=>{
  const ws=await makeWorkspace();const info={artifact_id:'art-1',path:ws.file1,sha256:'a'.repeat(64)};
  const {bridge}=makeBridge(ws,{mediaInfo:info});
  const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
  await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
  const note=join(ws.emptyDir,'note.txt');await writeFile(note,'text');
  const mediaPath=join(ws.emptyDir,'art-1.wav');await writeFile(mediaPath,Buffer.from('RIFF....WAVE'));
  for(const [path,expected] of [
    ['relative.wav','BAD_RESULT'],
    [join(ws.emptyDir,'missing.wav'),'BAD_RESULT'],
    [mediaPath+'\0','BAD_RESULT'],
    [note,'MEDIA_PATH_REJECTED'],
  ]){
    info.path=path;
    await assert.rejects(()=>bridge.dispatch({method:'media.url',artifact_id:'art-1'}),e=>e.code===expected);
  }
  let release;
  const client={async call(method){
    if(method==='media.info')return new Promise((resolve)=>{release=resolve;});
    if(method==='hello')return {protocol_version:1,epoch:'e',build:'b',features:[]};
    if(method==='project.create')return {project_id:'p-1',name:'demo'};
    return {};
  }};
  const ws2=await makeWorkspace();
  const slow=makeBridge(ws2,{client});
  const c2=await slow.bridge.dispatch({method:'os.choose',kind:'create'});
  await slow.bridge.dispatch({method:'project.create',params:{path_token:c2.token}});
  const media2=join(ws2.emptyDir,'art-1.wav');await writeFile(media2,Buffer.from('RIFF....WAVE'));
  ws2.file1=await realpath(media2);
  const first=slow.bridge.dispatch({method:'media.url',artifact_id:'art-1'});
  await new Promise((resolve)=>setImmediate(resolve));
  await assert.rejects(()=>slow.bridge.dispatch({method:'media.url',artifact_id:'art-1'}),e=>e.code==='MEDIA_BUSY');
  release({artifact_id:'art-1',path:await realpath(media2),sha256:'a'.repeat(64)});
  assert.match((await first).url,/^foley:\/\/media\/asset\//);
});

test('ensureRegistry lifecycle and clear failures are contained',async()=>{
  const ws=await makeWorkspace();
  const {bridge}=makeBridge(ws,{useRealRegistry:true});
  await assert.rejects(()=>bridge.ensureRegistry(),e=>e.code==='NO_PROJECT');
  bridge.close();
  await assert.rejects(()=>bridge.ensureRegistry(),e=>e.code==='CONTROLLER_UNAVAILABLE');
  let clears=0;
  const throwing={async register(){return {token:'a'.repeat(64),url:`foley-media://asset/${'a'.repeat(64)}`};},
    revoke(){},clear(){clears++;throw new Error('clear');},handle(){}};
  const ws2=await makeWorkspace();
  const b2=makeBridge(ws2,{registry:throwing}).bridge;
  const pc=await b2.dispatch({method:'os.choose',kind:'create'});
  await b2.dispatch({method:'project.create',params:{path_token:pc.token}});
  await b2.ensureRegistry();b2.resetRenderer();
  const ws3=await makeWorkspace();
  const b3=makeBridge(ws3,{registry:throwing}).bridge;
  const pc3=await b3.dispatch({method:'os.choose',kind:'create'});
  await b3.dispatch({method:'project.create',params:{path_token:pc3.token}});
  await b3.ensureRegistry();b3.close();
  assert.ok(clears>=2);
});

test('project tokens must resolve to exactly one path',async()=>{
 const ws=await makeWorkspace();const {bridge,tokens}=makeBridge(ws);
 for(const method of ['project.create','project.open']){
  const kind=method==='project.create'?'create':'open';
  const token=tokens.mint(kind,[ws.emptyDir,ws.notEmpty],['a','b']);
  await assert.rejects(()=>bridge.dispatch({method,params:{path_token:token.token}}),
    e=>e.code==='BAD_TOKEN');
 }
});

test('freeze and close guard dialog/drop/media and repeated lifecycle calls',async()=>{
 const ws=await makeWorkspace();const {bridge}=makeBridge(ws);
 bridge.freeze('FROZEN');
 await assert.rejects(()=>bridge.dispatch({method:'os.choose',kind:'create'}),e=>e.code==='FROZEN');
 await assert.rejects(()=>bridge.dispatch({method:'os.drop',paths:[ws.file1]}),e=>e.code==='FROZEN');
 await assert.rejects(()=>bridge.dispatch({method:'media.url',artifact_id:'art-1'}),e=>e.code==='FROZEN');
 const other=makeBridge(ws).bridge;other.close();
 await assert.rejects(()=>other.dispatch({method:'media.url',artifact_id:'art-1'}),
   e=>e.code==='CONTROLLER_UNAVAILABLE');
 other.close();other.resetRenderer();
});

test('media artifact IDs are validated before any client call',async()=>{
 const ws=await makeWorkspace();const {bridge}=makeBridge(ws);
 const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
 await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
 for(const bad of [1,'','a'.repeat(201),'a/b','a\\b','a\0b','.','..','a:..']){
  await assert.rejects(()=>bridge.dispatch({method:'media.url',artifact_id:bad}),
    e=>e.code==='BAD_PARAMS');
 }
});

test('media info errors map through the bridge',async()=>{
 const ws=await makeWorkspace();let failure='timeout';
 const client={async call(method){
  if(method==='hello')return {protocol_version:1,epoch:'e',build:'b',features:[]};
  if(method==='project.create')return {project_id:'p-1',name:'demo'};
  if(method==='media.info'){
   if(failure==='timeout'){const e=new Error('slow');e.code='TIMEOUT';throw e;}
   if(failure==='coded'){const e=new Error('bad');e.code='E_MEDIA';throw e;}
   throw new Error('plain-media');
  }
  return {};
 }};
 const {bridge}=makeBridge(ws,{client});
 const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
 await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
 await assert.rejects(()=>bridge.dispatch({method:'media.url',artifact_id:'art-1'}),
   e=>e.code==='STATUS_UNKNOWN');
 failure='coded';
 await assert.rejects(()=>bridge.dispatch({method:'media.url',artifact_id:'art-1'}),
   e=>e.code==='E_MEDIA');
 failure='plain';
 await assert.rejects(()=>bridge.dispatch({method:'media.url',artifact_id:'art-1'}),
   e=>e.code==='CONTROLLER_UNAVAILABLE');
});

test('media root disappearance and registry result validation',async()=>{
 const ws=await makeWorkspace();
 const {bridge}=makeBridge(ws,{mediaInfo:{artifact_id:'art-1',path:ws.file1,sha256:'a'.repeat(64)}});
 const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
 await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
 await rm(ws.emptyDir,{recursive:true,force:true});
 await assert.rejects(()=>bridge.dispatch({method:'media.url',artifact_id:'art-1'}),
   e=>e.code==='BAD_RESULT');

 const ws2=await makeWorkspace();const token='a'.repeat(64);let mode='badToken';
 const registry={async register(){
  if(mode==='badToken')return {token:'bad',url:'foley-media://asset/bad'};
  if(mode==='badUrl')return {token,url:`foley-media://wrong/${token}`};
  if(mode==='badUrlType')return {token,url:42};
  return {token,url:undefined};
 },revoke(){},clear(){},async handle(){return new Response('ok');}};
 const second=makeBridge(ws2,{registry});
 const pc2=await second.bridge.dispatch({method:'os.choose',kind:'create'});
 await second.bridge.dispatch({method:'project.create',params:{path_token:pc2.token}});
 const mediaPath=join(ws2.emptyDir,'art-1.wav');await writeFile(mediaPath,Buffer.from('RIFF....WAVE'));
 ws2.file1=await realpath(mediaPath);
 await assert.rejects(()=>second.bridge.dispatch({method:'media.url',artifact_id:'art-1'}),e=>e.code==='BAD_RESULT');
 mode='badUrl';
 await assert.rejects(()=>second.bridge.dispatch({method:'media.url',artifact_id:'art-1'}),e=>e.code==='BAD_RESULT');
 mode='badUrlType';
 await assert.rejects(()=>second.bridge.dispatch({method:'media.url',artifact_id:'art-1'}),e=>e.code==='BAD_RESULT');
 mode='noUrl';
 assert.match((await second.bridge.dispatch({method:'media.url',artifact_id:'art-1'})).url,
   /^foley:\/\/media\/asset\//);
});

test('ensureRegistry rejects stale concurrent and post-close registries',async()=>{
 const ws=await makeWorkspace();const pending=[];
 const created=()=>({register(){},handle(){},revoke(){},clear(){}});
 const {bridge}=makeBridge(ws,{useRealRegistry:true,createRegistry:()=>new Promise(r=>pending.push(r))});
 const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
 await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
 const first=bridge.ensureRegistry();const second=bridge.ensureRegistry();
 pending[0](created());
 await assert.rejects(()=>first,e=>e.code==='MEDIA_BUSY');
 pending[1](created());
 await second;
 bridge.resetRenderer();
 const third=bridge.ensureRegistry();
 bridge.close();
 pending[2](created());
 await assert.rejects(()=>third,e=>e.code==='CONTROLLER_UNAVAILABLE');
});

test('import guard rejects after close, freeze or session reset',async()=>{
 for(const action of ['close','freeze','reset']){
  const ws=await makeWorkspace();let bridge;
  const client={async call(method,params){
   if(method==='hello')return {protocol_version:1,epoch:'e',build:'b',features:[]};
   if(method==='project.create')return {project_id:'p-1',name:'demo'};
   if(method==='import.preview'){
    if(action==='close')bridge.close();
    if(action==='freeze')bridge.freeze('FROZEN');
    if(action==='reset')bridge.resetRenderer();
    return {items:params.paths.map((p)=>({basename:p.split(/[\\/]/).pop(),size_bytes:1})),errors:[]};
   }
   return {};
  }};
  const made=makeBridge(ws,{client});bridge=made.bridge;
  const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
  await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
  const paths=Array.from({length:17},(_,i)=>join(ws.emptyDir,`f${i}.wav`));
  for(const p of paths)await writeFile(p,'x');
  const token=made.tokens.mint('files',paths,paths.map((p)=>p.split(/[\\/]/).pop()));
  await assert.rejects(()=>bridge.dispatch({method:'import.preview',params:{path_token:token.token}}),
    (e)=>e.code===(action==='close'?'CONTROLLER_UNAVAILABLE':action==='freeze'?'FROZEN':'SESSION_CHANGED'));
 }
});

test('media dispatch rejects session loss after info or registry creation',async()=>{
 const ws=await makeWorkspace();let bridge;
 const mediaPath=join(ws.emptyDir,'art-1.wav');
 const client={async call(method){
  if(method==='hello')return {protocol_version:1,epoch:'e',build:'b',features:[]};
  if(method==='project.create')return {project_id:'p-1',name:'demo'};
  if(method==='media.info'){
   bridge.close();
   return {artifact_id:'art-1',path:mediaPath,sha256:'a'.repeat(64)};
  }
  return {};
 }};
 const first=makeBridge(ws,{client});bridge=first.bridge;
 let pc=await bridge.dispatch({method:'os.choose',kind:'create'});
 await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
 await writeFile(mediaPath,Buffer.from('RIFF....WAVE'));
 await assert.rejects(()=>bridge.dispatch({method:'media.url',artifact_id:'art-1'}),
   e=>e.code==='CONTROLLER_UNAVAILABLE');

 const ws2=await makeWorkspace();let second;
 const registry={async register(){return {token:'a'.repeat(64),url:`foley-media://asset/${'a'.repeat(64)}`};},
  revoke(){},clear(){},async handle(){return new Response('ok');}};
 second=makeBridge(ws2,{useRealRegistry:true,createRegistry:async()=>{
  second.bridge.close();
  return registry;
 }});
 const bridge2=second.bridge;
 pc=await bridge2.dispatch({method:'os.choose',kind:'create'});
 await bridge2.dispatch({method:'project.create',params:{path_token:pc.token}});
 const mediaPath2=join(ws2.emptyDir,'art-1.wav');await writeFile(mediaPath2,Buffer.from('RIFF....WAVE'));
 ws2.file1=await realpath(mediaPath2);
 await assert.rejects(()=>bridge2.dispatch({method:'media.url',artifact_id:'art-1'}),
   e=>e.code==='CONTROLLER_UNAVAILABLE');

 const ws3=await makeWorkspace();let bridge3;
 const registry3={register(){},handle(){},revoke(){},
  get clear(){bridge3.close();return ()=>{};}};
 bridge3=makeBridge(ws3,{useRealRegistry:true,createRegistry:async()=>registry3}).bridge;
 pc=await bridge3.dispatch({method:'os.choose',kind:'create'});
 await bridge3.dispatch({method:'project.create',params:{path_token:pc.token}});
 const mediaPath3=join(ws3.emptyDir,'art-1.wav');await writeFile(mediaPath3,Buffer.from('RIFF....WAVE'));
 ws3.file1=await realpath(mediaPath3);
 await assert.rejects(()=>bridge3.dispatch({method:'media.url',artifact_id:'art-1'}),
   e=>e.code==='CONTROLLER_UNAVAILABLE');
});

test('revokeMedia contains clear failures on project close',async()=>{
 const ws=await makeWorkspace();let clears=0;
 const registry={async register(){return {token:'a'.repeat(64),url:`foley-media://asset/${'a'.repeat(64)}`};},
  revoke(){},clear(){clears++;throw new Error('clear');},async handle(){return new Response('ok');}};
 const second=makeBridge(ws,{registry});const bridge=second.bridge;
 const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
 await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
 await bridge.ensureRegistry();
 await bridge.dispatch({method:'project.close',params:{}});
 assert.ok(clears>=1);
});

test('media registry error codes without message are mapped',async()=>{
 const ws=await makeWorkspace();const token='a'.repeat(64);
 const registry={async register(){throw {code:'UNSAFE_MEDIA_PATH'};},
  revoke(){},clear(){},async handle(){return new Response('ok');}};
 const {bridge}=makeBridge(ws,{registry});
 const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
 await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
 const mediaPath=join(ws.emptyDir,'art-1.wav');await writeFile(mediaPath,Buffer.from('RIFF....WAVE'));
 ws.file1=await realpath(mediaPath);
 await assert.rejects(()=>bridge.dispatch({method:'media.url',artifact_id:'art-1'}),
   e=>e.code==='MEDIA_PATH_REJECTED');
});

test('resetRenderer revokes tokens and media but keeps the open project',async()=>{
  const ws=await makeWorkspace();let clears=0;
  const custom={async register(){return {token:'a'.repeat(64)}},revoke(){},
    clear(){clears++;},async handle(){return new Response(null,{status:404});}};
  const {bridge,tokens}=makeBridge(ws,{registry:custom});
  const pc=await bridge.dispatch({method:'os.choose',kind:'create'});
  await bridge.dispatch({method:'project.create',params:{path_token:pc.token}});
  const target=await bridge.dispatch({method:'os.choose',kind:'target'});
  await bridge.ensureRegistry();
  bridge.resetRenderer();
  assert.equal(tokens.size(),0);
  assert.equal(clears,1);
  assert.equal(bridge.projectId(),'p-1');
  assert.equal(bridge.projectEpoch(),null);
  assert.throws(()=>tokens.resolve('target',target.token),e=>e.code==='BAD_TOKEN');
  const out=await bridge.dispatch({method:'tracks.list',params:{}});
  assert.deepEqual(out,{items:[]});
});
