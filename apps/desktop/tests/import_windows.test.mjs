import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdtemp,mkdir,readFile,realpath,rm,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {expandPaths,importWindows,MAX_FILES,SUPPORTED_EXTENSIONS} from '../main/lib/import_windows.mjs';

function sha(s){return createHash('sha256').update(s).digest('hex');}

function makeClient(handler){
  const calls=[];
  return {
    calls,
    async call(method,params,timeout){
      calls.push({method,params,timeout});
      return handler(method,params,timeout,calls.length);
    },
  };
}

const noop=()=>{};

test('files import.commit chunked by 16 with stable deterministic tokens',async()=>{
  const paths=Array.from({length:40},(_,i)=>`C:\\src\\f${i}.wav`);
  const base='mut-1';
  const client=makeClient((method,params)=>{
    return {
      items:params.paths.map((p,i)=>({basename:p.split('\\').pop(),idx:i})),
      errors:[],
    };
  });
  const seen=[];
  const res=await importWindows({
    method:'import.commit',
    folder:false,
    params:{paths,mutation_token:base,copy_mode:'copy'},
    client,
    validateParams:(m,q)=>{for(const k of Object.keys(q))if(['token','params'].includes(k))throw new Error('BAD_PARAMS');seen.push(q);},
    validateResult:()=>{},
    guard:noop,
  });
  assert.equal(client.calls.length,3);
  assert.ok(client.calls.every(c=>Number.isSafeInteger(c.timeout)&&c.timeout>120000&&c.timeout<=15*60*1000));
  assert.deepEqual(client.calls.map(c=>c.params.paths.length),[16,16,8]);
  assert.deepEqual(client.calls.map(c=>c.params.mutation_token),[
    sha(`import.commit\u0000${base}\u00000`),
    sha(`import.commit\u0000${base}\u000016`),
    sha(`import.commit\u0000${base}\u000032`),
  ]);
  assert.equal(res.items.length,40);
  assert.equal(res.errors.length,0);
  for(const q of seen){
    assert.equal(q.copy_mode,'copy');
    assert.equal('token'in q,false);
    assert.equal('params'in q,false);
    assert.equal('file_limit'in q,false);
    assert.equal('file_offset'in q,false);
  }
});

test('files import.preview chunked by 16 and returns aggregate',async()=>{
  const paths=Array.from({length:17},(_,i)=>`C:\\src\\f${i}.wav`);
  const client=makeClient((method,params)=>({
    items:params.paths.map(p=>({basename:p})),
    errors:[],
  }));
  const res=await importWindows({
    method:'import.preview',
    folder:false,
    params:{paths},
    client,
    validateParams:noop,
    validateResult:noop,
    guard:noop,
  });
  assert.equal(client.calls.length,2);
  assert.equal(client.calls[0].params.paths.length,16);
  assert.equal(client.calls[1].params.paths.length,1);
  assert.equal('mutation_token'in client.calls[0].params,false);
  assert.equal(res.items.length,17);
});

test('too many files rejected before any call',async()=>{
  const paths=Array.from({length:501},(_,i)=>`C:\\src\\f${i}.wav`);
  const client=makeClient(()=>{throw new Error('should not call');});
  await assert.rejects(
    importWindows({method:'import.commit',folder:false,params:{paths,mutation_token:'m'},client,validateParams:noop,validateResult:noop,guard:noop}),
    (e)=>e.code==='TOO_MANY_FILES',
  );
  assert.equal(client.calls.length,0);
});

test('extension list and file limit match the engine',async()=>{
  const media=await readFile(new URL('../../../engine/foley_engine/lib/media.py',import.meta.url),'utf8');
  const block=/^FORMATS = \{([\s\S]*?)^\}/m.exec(media)[1];
  const engine=[...block.matchAll(/^\s*"([a-z0-9]+)":/gm)].map(m=>m[1]);
  assert.deepEqual([...SUPPORTED_EXTENSIONS].sort(),engine.sort());
  const ingest=await readFile(new URL('../../../engine/foley_engine/ingest.py',import.meta.url),'utf8');
  assert.equal(MAX_FILES,Number(/^MAX_FILES_PER_COMMIT = (\d+)/m.exec(ingest)[1]));
  const preload=await readFile(new URL('../preload/index.cjs',import.meta.url),'utf8');
  assert.equal(MAX_FILES,Number(/^const MAX_FILES=(\d+);/m.exec(preload)[1]));
});

test('expandPaths walks folders, keeps media only, sorts and removes duplicates',async(t)=>{
  const root=await realpath(await mkdtemp(join(tmpdir(),'foley-expand-')));
  t.after(()=>rm(root,{recursive:true,force:true}));
  await mkdir(join(root,'sub','deep'),{recursive:true});
  for(const f of ['b.wav','A.MP4','notes.txt','sub/c.flac','sub/deep/d.opus'])await writeFile(join(root,f),'xy');
  const got=await expandPaths([root,join(root,'b.wav'),join(root,'missing.wav')]);
  assert.deepEqual(new Set(got.paths),new Set(['A.MP4','b.wav','sub/c.flac','sub/deep/d.opus'].map(f=>join(root,f))));
  assert.equal(got.paths.length,4);
  assert.deepEqual(got.sizes,[2,2,2,2]);
  assert.deepEqual(got.errors.map(e=>[e.basename,e.code]).sort(),[['missing.wav','SOURCE_MISSING'],['notes.txt','UNSUPPORTED_SOURCE_FORMAT']]);
});

test('expandPaths accepts 500 files and rejects 501',async(t)=>{
  const root=await realpath(await mkdtemp(join(tmpdir(),'foley-expand-max-')));
  t.after(()=>rm(root,{recursive:true,force:true}));
  await Promise.all(Array.from({length:500},(_,i)=>writeFile(join(root,`f${i}.wav`),'x')));
  assert.equal((await expandPaths([root])).paths.length,500);
  await writeFile(join(root,'one-more.wav'),'x');
  await assert.rejects(expandPaths([root]),(e)=>e.code==='TOO_MANY_FILES');
});

test('preview refs identify files even with equal names; commit sends the chosen stream',async()=>{
  const paths=['C:\\a\\take.mkv','C:\\b\\take.mkv','C:\\b\\z.wav'];
  const preview=makeClient((m,q)=>({items:q.paths.map(p=>({basename:p.split('\\').pop(),path:p})).reverse(),errors:[]}));
  const seen=await importWindows({method:'import.preview',params:{paths},client:preview,validateParams:noop,validateResult:noop,guard:noop});
  assert.equal(seen.items.length,3);
  for(const item of seen.items)assert.equal(paths[item.ref],item.path);
  const commit=makeClient((m,q)=>({items:q.paths.map(p=>({basename:p})),errors:[]}));
  await importWindows({method:'import.commit',params:{paths,mutation_token:'m'},streams:{1:3},client:commit,validateParams:noop,validateResult:noop,guard:noop});
  assert.deepEqual(commit.calls.map(c=>[c.params.paths,c.params.stream_index]),
    [[[paths[0]],undefined],[[paths[1]],3],[[paths[2]],undefined]]);
  assert.equal(new Set(commit.calls.map(c=>c.params.mutation_token)).size,3);
});

test('large files are committed in small packets with progress',async()=>{
  const paths=Array.from({length:5},(_,i)=>`C:\\src\\f${i}.mkv`);
  const client=makeClient((m,q)=>({items:q.paths.map(p=>({basename:p})),errors:[]}));
  const progress=[];
  await importWindows({method:'import.commit',params:{paths,mutation_token:'m'},sizes:[3e8,3e8,3e8,1,1],client,validateParams:noop,validateResult:noop,guard:noop,onProgress:p=>progress.push([p.done,p.total])});
  assert.deepEqual(client.calls.map(c=>c.params.paths.length),[1,1,1,2]);
  assert.deepEqual(progress,[[0,5],[1,5],[2,5],[3,5],[5,5]]);
});

test('missing mutation_token on files => BAD_PARAMS from validator',async()=>{
  const client=makeClient(()=>({items:[],errors:[]}));
  await assert.rejects(
    importWindows({
      method:'import.commit',folder:false,params:{paths:['C:\\a.wav']},client,
      validateParams:()=>{throw new Error('BAD_PARAMS');},
      validateResult:noop,guard:noop,
    }),
    (e)=>e.message==='BAD_PARAMS',
  );
});

test('late RPC failure => IMPORT_PARTIAL',async()=>{
  const paths=Array.from({length:32},(_,i)=>`C:\\src\\f${i}.wav`);
  const client=makeClient((method,params,calls)=>{
    return {items:params.paths.map(p=>({basename:p})),errors:[]};
  });
  let n=0;
  const failing={
    calls:[],
    async call(method,params){
      n++;
      if(n===2){const e=new Error('BOOM');e.code='STALE_STATE';throw e;}
      return {items:params.paths.slice(0,1).map(()=>({basename:'x'})),errors:[]};
    },
  };
  await assert.rejects(
    importWindows({method:'import.commit',folder:false,params:{paths,mutation_token:'m'},client:failing,validateParams:noop,validateResult:noop,guard:noop}),
    (e)=>e.code==='IMPORT_PARTIAL',
  );
});

test('first page timeout => STATUS_UNKNOWN',async()=>{
  const paths=['C:\\src\\a.wav'];
  const client={async call(){const e=new Error('TIMEOUT');e.code='TIMEOUT';throw e;}};
  await assert.rejects(
    importWindows({method:'import.commit',folder:false,params:{paths,mutation_token:'m'},client,validateParams:noop,validateResult:noop,guard:noop}),
    (e)=>e.code==='STATUS_UNKNOWN',
  );
});

test('guard is called before and after each RPC and its error propagates',async()=>{
  const paths=Array.from({length:16},(_,i)=>`C:\\src\\f${i}.wav`);
  let calls=0;
  const client=makeClient((method,params)=>({items:params.paths.map(p=>({basename:p})),errors:[]}));
  await importWindows({
    method:'import.commit',folder:false,params:{paths,mutation_token:'m'},client,
    validateParams:noop,validateResult:noop,guard:()=>{calls++;},
  });
  assert.equal(calls,client.calls.length*2);

  const guardErr=new Error('SESSION_CHANGED');guardErr.code='SESSION_CHANGED';
  let g=0;
  await assert.rejects(
    importWindows({
      method:'import.commit',folder:false,params:{paths,mutation_token:'m'},client,
      validateParams:noop,validateResult:noop,
      guard:()=>{g++;if(g===2)throw guardErr;},
    }),
    (e)=>e===guardErr,
  );
});

test('results are aggregated and no internal fields leak into params',async()=>{
  const paths=Array.from({length:16},(_,i)=>`C:\\src\\f${i}.wav`);
  const client=makeClient((method,params)=>({
    items:params.paths.map((p,i)=>({basename:p,assignment_id:`a${i}`})),
    errors:[],
  }));
  await importWindows({
    method:'import.commit',folder:false,params:{paths,mutation_token:'m'},client,
    validateParams:noop,validateResult:noop,guard:noop,
  });
  const q=client.calls[0].params;
  assert.deepEqual(Object.keys(q).sort(),['mutation_token','paths']);
});

test('long sources are committed one per call, short ones together',async()=>{
  const MB=1024*1024;
  const paths=['a','b','c','d','e'].map(n=>`C:\\src\\${n}.mp3`);
  const client=makeClient((m,params)=>({items:params.paths.map(p=>({basename:p})),errors:[]}));
  await importWindows({
    method:'import.commit',params:{paths,mutation_token:'m'},sizes:[MB,MB,28*MB,28*MB,900*MB],client,
    validateParams:noop,validateResult:noop,guard:noop,
  });
  assert.deepEqual(client.calls.map(c=>c.params.paths.length),[3,1,1]);
});
