import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,open,writeFile,rm,symlink,realpath,mkdir} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {createHash} from 'node:crypto';
import {createMediaRegistry} from '../main/lib/media_registry.mjs';
const data=Buffer.from('0123456789');const hash=createHash('sha256').update(data).digest('hex');
async function fixture(t,opts={}){
 const root=await realpath(await mkdtemp(join(tmpdir(),'foley-media-')));const path=join(root,'clip.wav');await writeFile(path,data);
 const registry=await createMediaRegistry({root,...opts});t.after(async()=>{registry.clear();await rm(root,{recursive:true,force:true});});return {root,path,registry};
}
test('real bytes via GET, Range and HEAD',async t=>{const {path,registry:r}=await fixture(t);const {url}=await r.register({path,sha256:hash});
 const full=await r.handle(new Request(url));assert.equal(full.status,200);assert.equal(await full.text(),data.toString());
 const part=await r.handle(new Request(url,{headers:{Range:'bytes=2-4'}}));assert.equal(part.status,206);assert.equal(part.headers.get('Content-Range'),'bytes 2-4/10');assert.equal(await part.text(),'234');
 const head=await r.handle(new Request(url,{method:'HEAD',headers:{Range:'bytes=2-4'}}));assert.equal(head.status,200);assert.equal(head.headers.get('Content-Length'),'10');assert.equal(await head.text(),'');
 const bad=await r.handle(new Request(url,{headers:{Range:'bytes=99-'}}));assert.equal(bad.status,416);assert.equal(bad.headers.get('Content-Range'),'bytes */10');});
test('reject URL tricks, unauthorized methods, revocation',async t=>{const {path,registry:r}=await fixture(t);const {url,token}=await r.register({path,sha256:hash});
 for(const u of [url+'?x=1',url+'/x',url.replace('asset','other'),url.slice(0,-1)])assert.equal((await r.handle(new Request(u))).status,404);
 assert.equal((await r.handle(new Request(url,{method:'POST'}))).status,405);r.revoke(token);assert.equal((await r.handle(new Request(url))).status,404);});
test('reject incorrect hash and changed file',async t=>{const {path,registry:r}=await fixture(t);await assert.rejects(r.register({path,sha256:'0'.repeat(64)}),/MEDIA_HASH_MISMATCH/);
 const {url}=await r.register({path,sha256:hash});await writeFile(path,Buffer.from('xxxxxxxxxxx'));assert.equal((await r.handle(new Request(url))).status,409);assert.equal((await r.handle(new Request(url))).status,404);});
test('reject traversal and external files',async t=>{const {root,path,registry:r}=await fixture(t);await assert.rejects(r.register({path:join(root,'..','other.wav'),sha256:hash}));await assert.rejects(r.register({path:root+'/../'+root.split('/').pop()+'/clip.wav',sha256:hash}));assert.ok(path);});
test('reject symlink if OS supports it',async t=>{const {root,path,registry:r}=await fixture(t);const alias=join(root,'alias.wav');try{await symlink(path,alias);}catch(e){if(['EPERM','EACCES','ENOSYS'].includes(e.code)){t.skip('symlink privilege unavailable');return;}throw e;}await assert.rejects(r.register({path:alias,sha256:hash}),/UNSAFE_MEDIA_PATH/);});
test('aborting a media request destroys the active stream',async t=>{const {path,registry:r}=await fixture(t);const {url}=await r.register({path,sha256:hash});
 const controller=new AbortController();const response=await r.handle(new Request(url,{signal:controller.signal}));controller.abort();
 await assert.rejects(()=>response.text());assert.ok(path);});
test('registry configuration and root validation',async t=>{const root=await realpath(await mkdtemp(join(tmpdir(),'foley-media-cfg-')));t.after(async()=>{await rm(root,{recursive:true,force:true});});
 for(const opts of [{root:'relative'},{root,ttlMs:0},{root,maxTokens:0},{root,maxTokens:1025},{root,maxBytes:0},{root,now:1}]){
  await assert.rejects(createMediaRegistry(opts),/BAD_REGISTRY_CONFIG/);
 }
 const fileRoot=join(root,'not-a-dir');await writeFile(fileRoot,'x');
 await assert.rejects(createMediaRegistry({root:fileRoot}),/BAD_ROOT/);
});
test('flac descriptor and directory descriptor rejection',async t=>{const root=await realpath(await mkdtemp(join(tmpdir(),'foley-media-flac-')));t.after(async()=>{await rm(root,{recursive:true,force:true});});
 const path=join(root,'clip.flac');await writeFile(path,data);const registry=await createMediaRegistry({root});
 const {url}=await registry.register({path,sha256:hash});const res=await registry.handle(new Request(url));
 assert.equal(res.status,200);assert.equal(res.headers.get('Content-Type'),'audio/flac');assert.equal(await res.text(),data.toString());
 const dir=join(root,'dir.wav');await mkdir(dir);
 await assert.rejects(registry.register({path:dir,sha256:hash}),/UNSAFE_MEDIA_FILE/);
});
test('stream limit and already-aborted request',async t=>{const {path,registry:r}=await fixture(t);
 const big=Buffer.alloc(1024*1024,7);await writeFile(path,big);const bigHash=createHash('sha256').update(big).digest('hex');
 const {url}=await r.register({path,sha256:bigHash});
 const controllers=[];const readers=[];
 for(let i=0;i<4;i++){
  const controller=new AbortController();controllers.push(controller);
  const res=await r.handle(new Request(url,{signal:controller.signal}));
  assert.equal(res.status,200);readers.push(res.body.getReader());
 }
 // Ein fuenfter Strom verdraengt den aeltesten, statt abgewiesen zu werden.
 const fifth=await r.handle(new Request(url));assert.equal(fifth.status,200);
 assert.equal((await fifth.arrayBuffer()).byteLength,big.length);
 await assert.rejects(async()=>{while(!(await readers[0].read()).done);});
 for(const reader of readers.slice(1))await reader.cancel().catch(()=>{});
 for(const controller of controllers)controller.abort();
 const aborted=new AbortController();aborted.abort();
 const late=await r.handle(new Request(url,{signal:aborted.signal}));
 assert.ok([200,404].includes(late.status));await late.text();
});
test('descriptor, empty-file and size-limit validation',async t=>{const root=await realpath(await mkdtemp(join(tmpdir(),'foley-media-limits-')));t.after(async()=>{await rm(root,{recursive:true,force:true});});
 const registry=await createMediaRegistry({root});
 await assert.rejects(registry.register({path:1,sha256:hash}),/BAD_MEDIA_DESCRIPTOR/);
 const mp3=join(root,'clip.mp3');await writeFile(mp3,data);
 await assert.rejects(registry.register({path:mp3,sha256:hash}),/BAD_MEDIA_DESCRIPTOR/);
 const empty=join(root,'empty.wav');await writeFile(empty,'');
 await assert.rejects(registry.register({path:empty,sha256:hash}),/MEDIA_CHANGED/);
 const big=join(root,'big.wav');await writeFile(big,Buffer.alloc(32,1));
 const small=await createMediaRegistry({root,maxBytes:10});
 await assert.rejects(small.register({path:big,
   sha256:createHash('sha256').update(Buffer.alloc(32,1)).digest('hex')}),/MEDIA_TOO_LARGE/);
});
test('revoke destroys active streams',async t=>{const {path,registry:r}=await fixture(t);const {url,token}=await r.register({path,sha256:hash});
 const response=await r.handle(new Request(url));const reader=response.body.getReader();
 r.revoke(token);await assert.rejects(reader.read());
});
test('concurrent registrations respect the token limit after hashing',async t=>{
 let clock=0;
 const root=await realpath(await mkdtemp(join(tmpdir(),'foley-media-race-')));t.after(async()=>{await rm(root,{recursive:true,force:true});});
 const path=join(root,'clip.wav');await writeFile(path,data);
 const registry=await createMediaRegistry({root,maxTokens:1,now:()=>clock});
 const results=await Promise.allSettled([
  registry.register({path,sha256:hash}),registry.register({path,sha256:hash}),
 ]);
 assert.equal(results.filter((r)=>r.status==='fulfilled').length,1);
 assert.equal(results.filter((r)=>r.status==='rejected')[0].reason.message,'MEDIA_TOKEN_LIMIT');
});
test('token expiry during checkedOpen yields 404',async t=>{
 const root=await realpath(await mkdtemp(join(tmpdir(),'foley-media-expire-race-')));t.after(async()=>{await rm(root,{recursive:true,force:true});});
 const path=join(root,'clip.wav');await writeFile(path,data);let phase=false;let handleCalls=0;
 const registry=await createMediaRegistry({root,ttlMs:10,now:()=>{
  if(!phase)return 0;handleCalls++;return handleCalls===1?0:1000;
 }});
 const {url}=await registry.register({path,sha256:hash});phase=true;
 assert.equal((await registry.handle(new Request(url))).status,404);
});
test('expiry and bounded capability registry',async t=>{let clock=100;const {path,registry:r}=await fixture(t,{now:()=>clock,ttlMs:20,maxTokens:1});const {url}=await r.register({path,sha256:hash});await assert.rejects(r.register({path,sha256:hash}),/MEDIA_TOKEN_LIMIT/);clock=121;assert.equal((await r.handle(new Request(url))).status,404);assert.ok((await r.register({path,sha256:hash})).url);});
test('engine-verified size replaces hashing; a different size means changed',async t=>{const {path,registry:r}=await fixture(t);
 // Der falsche Hash beweist, dass die Datei nicht noch einmal gelesen wird.
 const {url}=await r.register({path,sha256:'0'.repeat(64),sizeBytes:data.length});assert.equal((await r.handle(new Request(url))).status,200);
 await assert.rejects(r.register({path,sha256:hash,sizeBytes:data.length+1}),/MEDIA_CHANGED/);
 await assert.rejects(r.register({path,sha256:hash,sizeBytes:-1}),/BAD_MEDIA_DESCRIPTOR/);});
test('file beyond 128 MiB is served by range, also from its end',async t=>{const {root,registry:r}=await fixture(t);
 const path=join(root,'long.wav');const size=200*1024*1024;const h=await open(path,'w');await h.write(Buffer.from('TAIL'),0,4,size-4);await h.close();
 const {url}=await r.register({path,sha256:'0'.repeat(64),sizeBytes:size});
 const res=await r.handle(new Request(url,{headers:{Range:`bytes=${size-4}-`}}));
 assert.equal(res.status,206);assert.equal(res.headers.get('Content-Range'),`bytes ${size-4}-${size-1}/${size}`);assert.equal(await res.text(),'TAIL');});
test('token stays valid while it is used and while a stream is open',async t=>{let clock=0;const {path,registry:r}=await fixture(t,{now:()=>clock,ttlMs:20});
 const {url}=await r.register({path,sha256:hash});
 for(clock=15;clock<=60;clock+=15)assert.equal(await (await r.handle(new Request(url))).text(),data.toString());
 const big=Buffer.alloc(8*1024*1024,7);await writeFile(path,big);const long=(await r.register({path,sha256:'0'.repeat(64),sizeBytes:big.length})).url;
 const held=await r.handle(new Request(long));clock+=1000;const again=await r.handle(new Request(long,{headers:{Range:'bytes=0-3'}}));assert.equal(again.status,206);await again.arrayBuffer();
 assert.equal((await held.arrayBuffer()).byteLength,big.length);});
