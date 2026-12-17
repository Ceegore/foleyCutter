import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,writeFile,rm,symlink,realpath} from 'node:fs/promises';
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
test('expiry and bounded capability registry',async t=>{let clock=100;const {path,registry:r}=await fixture(t,{now:()=>clock,ttlMs:20,maxTokens:1});const {url}=await r.register({path,sha256:hash});await assert.rejects(r.register({path,sha256:hash}),/MEDIA_TOKEN_LIMIT/);clock=121;assert.equal((await r.handle(new Request(url))).status,404);assert.ok((await r.register({path,sha256:hash})).url);});
