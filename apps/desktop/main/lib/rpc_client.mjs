// Reference Main-process transport, not Renderer IPC or a product controller.
import {spawn} from 'node:child_process';
import {isAbsolute} from 'node:path';
import {TextDecoder} from 'node:util';
const LIMIT=1024*1024;
const MAX_CALL_TIMEOUT_MS=15*60*1000;
const own=(o,k)=>Object.hasOwn(o,k);
const obj=x=>x!==null&&typeof x==='object'&&!Array.isArray(x);
const exact=(x,keys)=>obj(x)&&Object.keys(x).length===keys.length&&keys.every(k=>own(x,k));
export class RpcFailure extends Error {
  // `text`/`details` kommen von der Engine; `message` bleibt der Code.
  constructor(code,{uncertain=false,remote=false,text=null,details=null}={}) {super(code);this.code=code;this.uncertain=uncertain;this.remote=remote;this.text=text;this.details=details;}
}
// Check duplicate keys, depth, safe numbers and Unicode before using JSON.parse.
export function strictParse(text) {
  let i=0;
  const ws=()=>{while(i<text.length&&/[ \r\n\t]/.test(text[i]))i++;};
  const fail=()=>{throw new RpcFailure('INVALID_JSON');};
  function string(){
    const begin=i++;
    while(i<text.length){const c=text[i++];if(c==='\\'){i++;continue;}if(c==='"'){
      const s=JSON.parse(text.slice(begin,i));
      for(const ch of s){const n=ch.codePointAt(0);if(n>=0xd800&&n<=0xdfff)fail();}return s;
    }}fail();
  }
  function value(depth){
    if(depth>64)fail();ws();const c=text[i];
    if(c==='"'){string();return;}
    if(c==='{'||c==='['){
      i++;ws();const end=c==='{'?'}':']';const keys=new Set();
      if(text[i]===end){i++;return;}
      while(true){
        if(c==='{'){if(text[i]!=='"')fail();const k=string();if(keys.has(k))fail();keys.add(k);ws();if(text[i++]!==':')fail();}
        value(depth+1);ws();if(text[i]===end){i++;return;}if(text[i++]!==',')fail();ws();
      }
    }
    const token=/(?:true|false|null|-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?)/y;token.lastIndex=i;
    const m=token.exec(text);if(!m)fail();i=token.lastIndex;
    if(!['true','false','null'].includes(m[0])){const n=Number(m[0]);if(!Number.isFinite(n)||(Number.isInteger(n)&&!Number.isSafeInteger(n)))fail();}
  }
  try{value(0);ws();if(i!==text.length)fail();return JSON.parse(text);}catch{fail();}
}
// Reject non-JSON values before stringify silently changes/omits them.
function assertDto(x,depth=0){
  if(depth>64)throw new RpcFailure('INVALID_PARAMS');
  if(x===null||typeof x==='boolean'||typeof x==='string')return;
  if(typeof x==='number'&&Number.isFinite(x)&&(!Number.isInteger(x)||Number.isSafeInteger(x)))return;
  if(Array.isArray(x)){for(const v of x)assertDto(v,depth+1);return;}
  if(obj(x)&&[Object.prototype,null].includes(Object.getPrototypeOf(x))){for(const v of Object.values(x))assertDto(v,depth+1);return;}
  throw new RpcFailure('INVALID_PARAMS');
}
export class RpcClient {
  #child;#pending=new Map();#expired=new Set();#next=0;#buffer=Buffer.alloc(0);#closed=false;#closing=false;#closePromise;#maxPending;#maxLine;#methods;
  constructor({executable,args,cwd,methods,maxPending=16,maxLine=LIMIT,env=process.env}){
    if(!isAbsolute(executable)||!isAbsolute(cwd)||!Array.isArray(args)||!args.every(a=>typeof a==='string')||!Array.isArray(methods)||!methods.every(m=>typeof m==='string')||!Number.isSafeInteger(maxPending)||maxPending<1||maxPending>64||!Number.isSafeInteger(maxLine)||maxLine<128||maxLine>LIMIT)throw new RpcFailure('BAD_CONFIG');
    this.#methods=new Set(methods);this.#maxPending=maxPending;this.#maxLine=maxLine;
    this.#child=spawn(executable,args,{cwd,env,shell:false,windowsHide:true,stdio:['pipe','pipe','pipe']});
    const child=this.#child;
    this.#closePromise=new Promise(resolve=>child.once('close',(code,signal)=>{this.#fail('CONTROLLER_CLOSED',false);resolve({code,signal});}));
    child.on('error',()=>this.#fail('CONTROLLER_ERROR'));
    child.stdin.on('error',()=>this.#fail('STDIN_ERROR'));
    child.stdout.on('error',()=>this.#fail('STDOUT_ERROR'));
    child.stderr.on('error',()=>this.#fail('STDERR_ERROR'));
    // Drain independently. No raw params/paths are logged by this helper.
    child.stderr.resume();
    child.stdout.on('data',chunk=>{try{this.#receive(chunk);}catch{this.#fail('PROTOCOL_ERROR');}});
    child.stdout.on('end',()=>{if(this.#buffer.length)this.#fail('TRUNCATED_FRAME');else if(!this.#closing)this.#fail('STDOUT_CLOSED');});
  }
  #fail(code,kill=true){
    if(this.#closed)return;this.#closed=true;
    for(const p of this.#pending.values()){clearTimeout(p.timer);p.reject(new RpcFailure(code,{uncertain:true}));}
    this.#pending.clear();this.#expired.clear();this.#buffer=Buffer.alloc(0);
    if(kill)this.#child.kill();
  }
  #receive(chunk){
    if(this.#closed)return;
    let offset=0;
    while(offset<chunk.length){
      const nl=chunk.indexOf(10,offset);const end=nl===-1?chunk.length:nl+1;
      if(this.#buffer.length+end-offset>this.#maxLine)throw new RpcFailure('FRAME_LIMIT');
      this.#buffer=Buffer.concat([this.#buffer,chunk.subarray(offset,end)]);offset=end;
      if(nl===-1)return;
      const message=strictParse(new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(this.#buffer));this.#buffer=Buffer.alloc(0);
      const hasResult=obj(message)&&own(message,'result');const key=hasResult?'result':'error';
      if(!exact(message,['v','type','id',key])||message.v!==1||message.type!=='response'||typeof message.id!=='string')throw new RpcFailure('BAD_ENVELOPE');
      if(!hasResult&&(!exact(message.error,['code','message','retryable','details'])||typeof message.error.code!=='string'||typeof message.error.message!=='string'||typeof message.error.retryable!=='boolean'||!obj(message.error.details)))throw new RpcFailure('BAD_REMOTE_ERROR');
      if(this.#expired.delete(message.id))continue; // late response to known timeout
      const p=this.#pending.get(message.id);if(!p)throw new RpcFailure('UNEXPECTED_ID');
      this.#pending.delete(message.id);clearTimeout(p.timer);
      if(hasResult)p.resolve(message.result);else p.reject(new RpcFailure(message.error.code,{remote:true,text:message.error.message,details:message.error.details}));
    }
  }
  async call(method,params={},timeoutMs=5000){
    if(this.#closed||this.#closing)throw new RpcFailure('CONTROLLER_UNAVAILABLE');
    if(!this.#methods.has(method)||!obj(params)||!Number.isSafeInteger(timeoutMs)||timeoutMs<1||timeoutMs>MAX_CALL_TIMEOUT_MS)throw new RpcFailure('BAD_REQUEST');
    if(this.#pending.size>=this.#maxPending||this.#child.stdin.writableNeedDrain)throw new RpcFailure('BACKPRESSURE');
    // Bound expired IDs. Explicit restart/reconciliation, never silent replay.
    if(this.#expired.size>=256)throw new RpcFailure('RECONNECT_REQUIRED');
    assertDto(params);
    const id=`r-${++this.#next}`;
    const line=JSON.stringify({v:1,type:'request',id,method,params})+'\n';
    if(Buffer.byteLength(line)>this.#maxLine)throw new RpcFailure('FRAME_LIMIT');
    strictParse(line);
    return new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>{this.#pending.delete(id);this.#expired.add(id);reject(new RpcFailure('TIMEOUT',{uncertain:true}));},timeoutMs);
      this.#pending.set(id,{resolve,reject,timer});
      try{this.#child.stdin.write(line,'utf8',err=>{if(err)this.#fail('STDIN_ERROR');});}catch{this.#fail('STDIN_ERROR');}
    });
  }
  async close(graceMs=1000){
    if(!Number.isSafeInteger(graceMs)||graceMs<1||graceMs>30000)throw new RpcFailure('BAD_GRACE');
    this.#closing=true;
    this.#child.stdin.end();
    let timer;const result=await Promise.race([this.#closePromise,new Promise(resolve=>{timer=setTimeout(()=>resolve(null),graceMs);})]);clearTimeout(timer);
    if(result)return result;
    this.#fail('SHUTDOWN_TIMEOUT');this.#child.kill();
    let killTimer;const killed=await Promise.race([this.#closePromise,new Promise(resolve=>{killTimer=setTimeout(()=>resolve(null),graceMs);})]);clearTimeout(killTimer);
    if(!killed)throw new RpcFailure('SHUTDOWN_UNCONFIRMED',{uncertain:true});return killed;
  }
}
