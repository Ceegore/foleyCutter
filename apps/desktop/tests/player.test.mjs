import test from 'node:test';
import assert from 'node:assert/strict';
import {SequencePlayer} from '../main/lib/player.mjs';
test('sequence uses frozen order', async()=>{
  const heard=[]; const p=new SequencePlayer(async id=>heard.push(id));
  const queue=['a','b']; const result=p.play(queue); queue.push('c');
  assert.deepEqual(await result,{status:'ended',played:2}); assert.deepEqual(heard,['a','b']);
});
test('all failed loop terminates',async()=>{
  const p=new SequencePlayer(async()=>{throw Error('decode')});
  assert.deepEqual(await p.play(['a','b'],'loop'),{status:'all_failed',played:0});
});
test('late old completion cannot advance new playback',async()=>{
  let finish; const heard=[];const p=new SequencePlayer(id=>{heard.push(id);return id==='a'?new Promise(r=>finish=r):Promise.resolve()});
  const old=p.play(['a','b']); const fresh=p.play(['c']);finish();
  assert.deepEqual(await old,{status:'aborted',played:0});await fresh;assert.deepEqual(heard,['a','c']);
});
test('loop stops between rounds',async()=>{
  const heard=[];let p;p=new SequencePlayer(async id=>{heard.push(id);if(heard.length===4)p.stop()});
  assert.equal((await p.play(['a','b'],'loop')).status,'aborted');assert.deepEqual(heard,['a','b','a','b']);
});
test('stop during loop yield aborts before next round',async()=>{
  let p; let first=true;
  p=new SequencePlayer(async()=>{if(first){first=false;setTimeout(()=>p.stop(),0);}});
  assert.deepEqual(await p.play(['a'],'loop'),{status:'aborted',played:1});
});

test('stop in state callback does not start clip',async()=>{
  const heard=[];let p;p=new SequencePlayer(async id=>heard.push(id),s=>{if(s.status==='playing')p.stop()});
  assert.equal((await p.play(['a'])).status,'aborted');assert.deepEqual(heard,[]);
});
