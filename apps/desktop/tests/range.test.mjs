import {test} from 'node:test';
import assert from 'node:assert/strict';
import {byteRange} from '../main/lib/range.mjs';
test('closed',()=>assert.deepEqual(byteRange('bytes=2-4',10),{status:206,start:2,endExclusive:5,contentRange:'bytes 2-4/10'}));
test('suffix',()=>assert.equal(byteRange('bytes=-3',10).start,7));
test('open and clamp',()=>{assert.equal(byteRange('bytes=8-',10).endExclusive,10);assert.equal(byteRange('bytes=8-99',10).endExclusive,10)});
test('invalid',()=>{for(const r of ['bytes=10-','bytes=4-2','bytes=-0','bytes=0-1,3-4','bytes=9007199254740992-','foo']) assert.equal(byteRange(r,10).status,416)});
test('empty',()=>{assert.equal(byteRange(null,0).status,200);assert.equal(byteRange('bytes=0-',0).status,416)});
