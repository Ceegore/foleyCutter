import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {importWindows} from '../main/lib/import_windows.mjs';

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

test('too many file paths rejected with TOO_MANY_PATHS',async()=>{
  const paths=Array.from({length:501},(_,i)=>`C:\\src\\f${i}.wav`);
  const client=makeClient(()=>{throw new Error('should not call');});
  await assert.rejects(
    importWindows({method:'import.commit',folder:false,params:{paths,mutation_token:'m'},client,validateParams:noop,validateResult:noop,guard:noop}),
    (e)=>e.code==='TOO_MANY_PATHS',
  );
  assert.equal(client.calls.length,0);
});

test('folder paging: first call carries file_limit/file_offset, later carries listing_id',async()=>{
  const listing=sha('listing-1');
  const client=makeClient((method,params)=>{
    if(params.file_offset===0){
      return {
        items:[{basename:'a'},{basename:'b'}],
        errors:[{basename:'bad',code:'BAD_MEDIA'}],
        file_total:20,
        listing_id:listing,
      };
    }
    return {
      items:params.file_offset===16?[{basename:'c'}]:[],
      errors:[],
      file_total:20,
      listing_id:listing,
    };
  });
  const res=await importWindows({
    method:'import.commit',
    folder:true,
    params:{paths:['C:\\src'],mutation_token:'m2',recurse:true},
    client,
    validateParams:noop,
    validateResult:noop,
    guard:noop,
  });
  assert.equal(client.calls.length,2);
  const first=client.calls[0].params;
  assert.equal(first.file_limit,16);
  assert.equal(first.file_offset,0);
  assert.equal('listing_id'in first,false);
  assert.deepEqual(first.paths,['C:\\src']);
  assert.equal(first.mutation_token,sha('import.commit\u0000m2\u00000'));
  const second=client.calls[1].params;
  assert.equal(second.file_limit,16);
  assert.equal(second.file_offset,16);
  assert.equal(second.listing_id,listing);
  assert.equal(second.mutation_token,sha('import.commit\u0000m2\u000016'));
  assert.equal(res.items.length,3);
  assert.equal(res.errors.length,1);
});

test('folder empty enumeration (file_total 0) returns immediately',async()=>{
  const listing=sha('empty');
  const client=makeClient(()=>({items:[],errors:[],file_total:0,listing_id:listing}));
  const res=await importWindows({
    method:'import.preview',
    folder:true,
    params:{paths:['C:\\src'],recurse:true},
    client,
    validateParams:noop,
    validateResult:noop,
    guard:noop,
  });
  assert.equal(client.calls.length,1);
  assert.deepEqual(res,{items:[],errors:[]});
});

test('folder missing listing_id => BAD_RESULT on first page',async()=>{
  const client=makeClient(()=>({items:[],errors:[],file_total:5}));
  await assert.rejects(
    importWindows({method:'import.commit',folder:true,params:{paths:['C:\\src'],mutation_token:'m'},client,validateParams:noop,validateResult:noop,guard:noop}),
    (e)=>e.code==='BAD_RESULT',
  );
});

test('folder changed listing_id => IMPORT_PARTIAL',async()=>{
  const a=sha('L1'),b=sha('L2');
  const client=makeClient((method,params)=>{
    if(params.file_offset===0)return {items:[],errors:[],file_total:20,listing_id:a};
    return {items:[],errors:[],file_total:20,listing_id:b};
  });
  await assert.rejects(
    importWindows({method:'import.commit',folder:true,params:{paths:['C:\\src'],mutation_token:'m'},client,validateParams:noop,validateResult:noop,guard:noop}),
    (e)=>e.code==='IMPORT_PARTIAL',
  );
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
