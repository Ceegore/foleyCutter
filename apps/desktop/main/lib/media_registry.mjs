// Main-process reference only: opaque capability URLs, no renderer file paths.
// Trusted private root, not a Windows hostile-reparse/IPC authorization solution.
import { open, realpath, lstat } from 'node:fs/promises';
import { constants } from 'node:fs';
import { isAbsolute, relative, resolve, sep } from 'node:path';
import { randomBytes, createHash } from 'node:crypto';
import { Readable } from 'node:stream';
import { byteRange } from './range.mjs';

const inside = (root, path) => {const rel=relative(root,path); return rel!=='' && rel!=='..' && !rel.startsWith('..'+sep) && !isAbsolute(rel);};
const audioFormat = path => {const lower=path.toLowerCase(); if(lower.endsWith('.wav'))return {ext:'.wav',contentType:'audio/wav'}; if(lower.endsWith('.flac'))return {ext:'.flac',contentType:'audio/flac'}; return null;};
const stamp = s => [s.dev,s.ino,s.size,s.mtimeNs,s.ctimeNs].join(':');
const empty = (status,headers={}) => new Response(null,{status,headers:{'Cache-Control':'no-store',...headers}});
const tokenPattern = /^[a-f0-9]{64}$/;
export async function createMediaRegistry({root,ttlMs=300000,maxTokens=128,maxBytes=128*1024*1024,now=Date.now}) {
  if(!isAbsolute(root)||![ttlMs,maxTokens,maxBytes].every(n=>Number.isSafeInteger(n)&&n>0)||maxTokens>1024||typeof now!=='function') throw Error('BAD_REGISTRY_CONFIG');
  const base=await realpath(root);
  if(!(await lstat(root)).isDirectory()) throw Error('BAD_ROOT');
  const tokens=new Map();const active=new Map();
  const sweep=()=>{for(const [token,item] of tokens)if(item.expires<=now())revoke(token);};
  function revoke(token){tokens.delete(token);for(const stream of active.get(token)||[])stream.destroy();active.delete(token);}
  async function checkedOpen(path){
    if(!isAbsolute(path)||!inside(base,path)||await realpath(path)!==path)throw Error('UNSAFE_MEDIA_PATH');
    const before=await lstat(path,{bigint:true});if(!before.isFile())throw Error('UNSAFE_MEDIA_FILE');
    const h=await open(path,constants.O_RDONLY|(constants.O_NOFOLLOW||0));
    try{const s=await h.stat({bigint:true});if(!s.isFile()||stamp(s)!==stamp(before)||s.size<=0n||s.size>BigInt(maxBytes))throw Error('MEDIA_CHANGED_OR_LIMIT');return {h,s};}catch(e){await h.close();throw e;}
  }
  async function register({path,sha256}){
    // Only Main/Controller calls this after project+artifact authorization.
    const format=typeof path==='string'?audioFormat(path):null;
    if(typeof sha256!=='string'||!tokenPattern.test(sha256)||typeof path!=='string'||!isAbsolute(path)||resolve(path)!==path||!format)throw Error('BAD_MEDIA_DESCRIPTOR');
    sweep();if(tokens.size>=maxTokens)throw Error('MEDIA_TOKEN_LIMIT');
    const {h,s}=await checkedOpen(path);
    try{
      const hash=createHash('sha256');const buffer=Buffer.alloc(64*1024);let pos=0;
      while(pos<Number(s.size)){const {bytesRead}=await h.read(buffer,0,Math.min(buffer.length,Number(s.size)-pos),pos);if(!bytesRead)throw Error('MEDIA_CHANGED');hash.update(buffer.subarray(0,bytesRead));pos+=bytesRead;}
      if(hash.digest('hex')!==sha256||stamp(await h.stat({bigint:true}))!==stamp(s))throw Error('MEDIA_HASH_MISMATCH');
      // Concurrent registrations may have consumed the capacity while hashing.
      sweep();if(tokens.size>=maxTokens)throw Error('MEDIA_TOKEN_LIMIT');
      const token=randomBytes(32).toString('hex');tokens.set(token,{path,stamp:stamp(s),expires:now()+ttlMs,contentType:format.contentType});
      return {token,url:`foley-media://asset/${token}`};
    }finally{await h.close();}
  }
  async function handle(request){
    if(!['GET','HEAD'].includes(request.method))return empty(405,{Allow:'GET, HEAD'});
    // Exact URL prevents query/path tricks and accidental other hosts.
    const match=/^foley-media:\/\/asset\/([a-f0-9]{64})$/.exec(request.url);
    if(!match)return empty(404);const token=match[1];sweep();const item=tokens.get(token);if(!item)return empty(404);
    let h;
    try{
      const opened=await checkedOpen(item.path);h=opened.h;
      if(tokens.get(token)!==item||item.expires<=now()){await h.close();return empty(404);}
      if(stamp(opened.s)!==item.stamp){await h.close();revoke(token);return empty(409);}
      const format=audioFormat(item.path);
      if(!format||format.contentType!==item.contentType){await h.close();return empty(404);}
      const size=Number(opened.s.size),range=byteRange(request.method==='HEAD'?null:request.headers.get('range'),size);
      const headers={'Cache-Control':'no-store','Content-Type':item.contentType,'Accept-Ranges':'bytes','X-Content-Type-Options':'nosniff'};
      if(range.contentRange)headers['Content-Range']=range.contentRange;
      if(range.status===416){await h.close();return empty(416,headers);}
      headers['Content-Length']=String(range.endExclusive-range.start);
      if(request.method==='HEAD'){await h.close();return empty(200,headers);}
      // Bound concurrent streams per token; autoClose owns the same verified handle.
      const set=active.get(token)||new Set();if(set.size>=4){await h.close();return empty(429);}
      const stream=h.createReadStream({start:range.start,end:range.endExclusive-1,autoClose:true});
      set.add(stream);active.set(token,set);const cleanup=()=>{set.delete(stream);if(!set.size&&active.get(token)===set)active.delete(token);request.signal?.removeEventListener('abort',abort);};
      const abort=()=>stream.destroy();stream.once('close',cleanup);request.signal?.addEventListener('abort',abort,{once:true});
      if(request.signal?.aborted)abort();
      return new Response(Readable.toWeb(stream),{status:range.status,headers});
    }catch{if(h)await h.close().catch(()=>{});return empty(404);}
  }
  return {register,handle,revoke,clear(){for(const token of tokens.keys())revoke(token);}};
}
