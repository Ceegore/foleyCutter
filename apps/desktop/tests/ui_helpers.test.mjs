import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createMediaAdapter} from '../main/lib/media_adapter.mjs';
import {SequencePlayer} from '../main/lib/player.mjs';
import {validateKeymap,matchShortcut} from '../main/lib/keymap.mjs';
class FakeAudio extends EventTarget{
  paused=true;src='';loadCalls=0;playCalls=0;
  async play(){this.paused=false;this.playCalls++;}
  pause(){this.paused=true;}
  removeAttribute(n){if(n==='src')this.src='';}
  load(){this.loadCalls++;}
  emit(t){this.dispatchEvent(new Event(t));}
}
const tick=()=>new Promise(r=>setImmediate(r));
function fixture(extra={}){const elements=[];const a=createMediaAdapter({resolveUrl:id=>'authorized:'+id,makeAudio:()=>{const el=new FakeAudio();elements.push(el);return el;},...extra});return {a,elements};}
test('adapter resolves only on ended; pause and resume',async()=>{const {a,elements}=fixture();let done=false;const p=a.startClip('v1').then(()=>done=true);await tick();assert.equal(done,false);assert.equal(a.playing,true);assert.ok(a.pause());assert.equal(a.playing,false);assert.ok(await a.resume());elements[0].emit('ended');await p;assert.ok(done);assert.equal(elements[0].src,'');assert.equal(elements[0].loadCalls,1);});
test('abort during URL resolution never creates audio',async()=>{let finish;const {a,elements}=fixture({resolveUrl:()=>new Promise(r=>finish=r)});const c=new AbortController();const p=a.startClip('v',c.signal);c.abort();await assert.rejects(p,{name:'AbortError'});finish('authorized:v');await tick();assert.equal(elements.length,0);});
test('late event cannot resolve replacement',async()=>{const {a,elements}=fixture();const p=a.startClip('old');await tick();const q=a.startClip('new');await assert.rejects(p,{name:'AbortError'});await tick();let done=false;q.then(()=>done=true);elements[0].emit('ended');await tick();assert.equal(done,false);elements[1].emit('ended');await q;});
test('startup timeout and media error release resource',async()=>{const {a}=fixture({resolveUrl:()=>new Promise(()=>{}),startTimeoutMs:10});await assert.rejects(a.startClip('slow'),/MEDIA_START_TIMEOUT/);const other=fixture();const p=other.a.startClip('bad');await tick();other.elements[0].emit('error');await assert.rejects(p,/MEDIA_ERROR/);assert.equal(other.elements[0].src,'');});
test('play rejection is error, never counted as completed',async()=>{class Blocked extends FakeAudio{async play(){throw Error('blocked');}}const {a}=fixture({makeAudio:()=>new Blocked()});await assert.rejects(a.startClip('blocked'),/blocked/);});
test('default audio factory uses global Audio',async()=>{
  const original=globalThis.Audio;const made=[];
  class GlobalAudio extends FakeAudio{constructor(){super();made.push(this);}}
  globalThis.Audio=GlobalAudio;
  try{
    const a=createMediaAdapter({resolveUrl:id=>'authorized:'+id});
    const p=a.startClip('default');await tick();
    assert.equal(made.length,1);made[0].emit('ended');await p;
  }finally{globalThis.Audio=original;}
});
test('sequence uses one live element, stop aborts current',async()=>{const {a,elements}=fixture();const p=new SequencePlayer(a.startClip);const q=p.play(['1','2'],'loop');await tick();elements[0].emit('ended');await tick();assert.equal(elements.length,2);assert.equal(elements[0].paused,true);p.stop();assert.equal((await q).status,'aborted');assert.equal(elements[1].src,'');});
const row=(context,code,action,modifiers=[])=>({context,code,action,modifiers});const actions=['accept','reject','play'];
test('keymap context conflict and reserved keys',()=>{assert.throws(()=>validateKeymap([row('global','KeyA','accept'),row('review','KeyA','reject')],actions),/CONFLICT/);assert.throws(()=>validateKeymap([row('review','F4','play',['Alt'])],actions),/RESERVED/);assert.equal(validateKeymap([row('review','KeyA','accept'),row('editor','KeyA','play')],actions).length,2);});
test('keymap exact modifiers and no edit/repeat/IME/dialog interception',()=>{const map=validateKeymap([row('review','KeyA','accept'),row('global','Space','play')],actions);const e={code:'KeyA'};assert.equal(matchShortcut(e,'review',map),'accept');assert.equal(matchShortcut(e,'editor',map),null);for(const extra of [{repeat:true},{isComposing:true},{ctrlKey:true},{target:{tagName:'INPUT'}},{target:{isContentEditable:true}},{defaultPrevented:true},{getModifierState:()=>true}])assert.equal(matchShortcut({...e,...extra},'review',map),null);assert.equal(matchShortcut(e,'review',map,{modalOpen:true}),null);});
