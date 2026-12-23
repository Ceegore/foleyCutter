import {test} from 'node:test';
import assert from 'node:assert/strict';
import {byteRange} from '../main/lib/range.mjs';
import {importWindows} from '../main/lib/import_windows.mjs';
import {validateKeymap, matchShortcut} from '../main/lib/keymap.mjs';
import {extractRequests} from '../main/lib/request_ast.mjs';
import {SequencePlayer} from '../main/lib/player.mjs';
import {createMediaAdapter} from '../main/lib/media_adapter.mjs';

class FakeAudio extends EventTarget {
  paused = true;
  src = '';
  constructor() {super();this.playImpl = async () => {this.paused = false;};}
  async play() {return this.playImpl();}
  pause() {this.paused = true;}
  removeAttribute(name) {if (name === 'src') this.src = '';}
  load() {}
  emit(name) {this.dispatchEvent(new Event(name));}
}
const tick = () => new Promise((resolve) => setImmediate(resolve));

class DeferredAudio extends FakeAudio {
  constructor() {super();this.resolvePlay = null;this.rejectPlay = null;}
  play() {
    return new Promise((resolve, reject) => {
      this.resolvePlay = resolve;
      this.rejectPlay = reject;
    });
  }
}

test('range rejects invalid sizes', () => {
  for (const size of [-1, 1.5, NaN, Infinity, '10', null]) {
    assert.throws(() => byteRange('bytes=0-1', size), /INVALID_SIZE/);
  }
});

test('importWindows validates guard, paths and result shapes', async () => {
  const base = {
    method: 'import.preview', folder: false, params: {paths: ['C:\\a.wav']},
    client: {async call() {return {items: [], errors: []};}},
    validateParams() {}, validateResult() {}, guard() {},
  };
  await assert.rejects(() => importWindows({...base, guard: null}),
    (e) => e.code === 'BRIDGE_NO_GUARD');
  await assert.rejects(() => importWindows({...base, params: {}}),
    (e) => e.code === 'BAD_PARAMS');
  await assert.rejects(() => importWindows({
    ...base, client: {async call() {return {};}},
  }), (e) => e.code === 'BAD_RESULT');
  const paths = Array.from({length: 17}, (_, i) => `C:\\a${i}.wav`);
  let calls = 0;
  await assert.rejects(() => importWindows({
    ...base, params: {paths},
    client: {async call() {calls++; return calls === 1
      ? {items: [], errors: []} : {};}},
  }), (e) => e.code === 'IMPORT_PARTIAL');
});

test('keymap validates shape and editable/composed-path events', () => {
  const row = (context, code, action, modifiers = []) =>
    ({context, code, action, modifiers});
  assert.throws(() => validateKeymap(null, []), /BAD_KEYMAP/);
  assert.throws(() => validateKeymap([], null), /BAD_KEYMAP/);
  const bads = [
    null,
    {context: 'review', code: 'KeyA', action: 'accept'},
    {context: 'bogus', code: 'KeyA', action: 'accept', modifiers: []},
    {context: 'review', code: 1, action: 'accept', modifiers: []},
    {context: 'review', code: 'Key?', action: 'accept', modifiers: []},
    {context: 'review', code: 'KeyA', action: 'accept', modifiers: 'Ctrl'},
    {context: 'review', code: 'KeyA', action: 'accept', modifiers: ['Ctrl', 'Ctrl']},
    {context: 'review', code: 'KeyA', action: 'accept', modifiers: ['AltGraph']},
    {context: 'review', code: 'KeyA', action: 'bogus', modifiers: []},
  ];
  for (const bad of bads) assert.throws(() => validateKeymap([bad], ['accept']), /BAD_BINDING/);
  assert.throws(() => validateKeymap([row('review', 'KeyA', 'accept', ['Meta'])], ['accept']),
    /RESERVED_SHORTCUT/);
  const map = validateKeymap([row('review', 'KeyA', 'accept')], ['accept']);
  for (const target of [{tagName: 'INPUT'}, {tagName: 'TEXTAREA'}, {tagName: 'SELECT'},
                        {tagName: 'BUTTON'}, {getAttribute: () => 'textbox'},
                        {getAttribute: () => 'combobox'}, {getAttribute: () => 'slider'},
                        {getAttribute: () => 'spinbutton'}]) {
    assert.equal(matchShortcut({code: 'KeyA', target}, 'review', map), null);
  }
  assert.equal(matchShortcut({code: 'KeyA', composedPath: () => [{tagName: 'INPUT'}]},
    'review', map), null);
  assert.equal(matchShortcut({code: 'KeyA'}, 'bogus', map), null);
  assert.equal(matchShortcut({code: 'KeyA', composedPath: () => []}, 'review', map), 'accept');
  const ctrl = validateKeymap([row('review', 'KeyA', 'accept', ['Ctrl'])], ['accept']);
  assert.equal(matchShortcut({code: 'KeyA', ctrlKey: true}, 'review', ctrl), 'accept');
  for (const extra of [{altKey: true}, {shiftKey: true}, {metaKey: true}]) {
    assert.equal(matchShortcut({code: 'KeyA', ...extra}, 'review', ctrl), null);
  }
});

test('request AST handles deep inline limits, empty tables and sectionless nodes', () => {
  const t = (value) => ({type: 'text', value});
  const h = (value) => ({type: 'heading', children: [t(value)]});
  const p = (value) => ({type: 'paragraph', children: [t(value)]});
  const root = (...children) => ({type: 'root', children});
  let deep = t('deep');
  for (let i = 0; i < 34; i++) deep = {type: 'strong', children: [deep]};
  assert.throws(() => extractRequests(root({type: 'heading', children: [deep]})), /AST_LIMIT/);
  const got = extractRequests(root(
    h('Request: R'), p('Name: x'),
    {type: 'thematicBreak'},
    {type: 'table'},
  ));
  assert.deepEqual(got.issues.map((i) => i.code), ['UNSUPPORTED_SECTION_CONTENT']);
});

test('player validates queue and supports single mode', async () => {
  const p = new SequencePlayer(async () => {});
  for (const ids of [[], 'x']) {
    await assert.rejects(() => p.play(ids), /BAD_QUEUE/);
  }
  await assert.rejects(() => p.play(['a'], 'bad'), /BAD_QUEUE/);
  const heard = [];
  const q = new SequencePlayer(async (id) => {heard.push(id);});
  assert.deepEqual(await q.play(['a', 'b'], 'single'), {status: 'ended', played: 1});
  assert.deepEqual(heard, ['a']);
});

test('media adapter rejects invalid config and handles early failures', async () => {
  for (const args of [{}, {resolveUrl: () => '', makeAudio: null},
                      {resolveUrl: () => '', startTimeoutMs: 0},
                      {resolveUrl: () => '', startTimeoutMs: 1.5}]) {
    assert.throws(() => createMediaAdapter(args), /BAD_ADAPTER_CONFIG/);
  }
  const a = createMediaAdapter({resolveUrl: () => '', makeAudio: () => new FakeAudio()});
  assert.equal(a.pause(), false);
  assert.equal(await a.resume(), false);
  const controller = new AbortController();controller.abort();
  await assert.rejects(() => a.startClip('x', controller.signal), {name: 'AbortError'});
  await assert.rejects(() => a.startClip('empty'), /MEDIA_URL_INVALID/);
  const nonString = createMediaAdapter({resolveUrl: () => 42,
    makeAudio: () => new FakeAudio()});
  await assert.rejects(() => nonString.startClip('number'), /MEDIA_URL_INVALID/);
  const bad = createMediaAdapter({resolveUrl: () => {throw 'bad';},
    makeAudio: () => new FakeAudio()});
  await assert.rejects(() => bad.startClip('x'), /MEDIA_PLAY_FAILED/);
  const started = createMediaAdapter({resolveUrl: () => 'authorized:x',
    makeAudio: () => new FakeAudio()});
  const pending = started.startClip('x');await tick();
  started.stop();await assert.rejects(pending, {name: 'AbortError'});
  assert.equal(started.pause(), false);

  class ThrowingCleanup extends FakeAudio {
    pause() {throw new Error('pause');}
  }
  const cleanup = createMediaAdapter({resolveUrl: () => 'authorized:x',
    makeAudio: () => new ThrowingCleanup()});
  const ended = cleanup.startClip('x');await tick();cleanup.stop();
  await assert.rejects(ended, {name: 'AbortError'});

  class DeferredPlay extends FakeAudio {
    constructor() {super();this.pending = [];this.delay = false;}
    play() {
      if (!this.delay) return super.play();
      return new Promise((resolve, reject) => this.pending.push({resolve, reject}));
    }
  }
  let element;
  const adapter = createMediaAdapter({resolveUrl: () => 'authorized:x',
    makeAudio: () => (element = new DeferredPlay())});
  const clip2 = adapter.startClip('x');await tick();
  adapter.pause();
  element.delay = true;
  const resumeReject = adapter.resume();
  adapter.stop();
  await assert.rejects(clip2, {name: 'AbortError'});
  element.pending.shift().reject(new Error('late'));
  assert.equal(await resumeReject, false);
  assert.equal(await adapter.resume(), false);

  let element2;
  const adapter2 = createMediaAdapter({resolveUrl: () => 'authorized:x',
    makeAudio: () => (element2 = new DeferredPlay())});
  const clip3 = adapter2.startClip('x');await tick();
  adapter2.pause();element2.delay = true;
  const resumeResolve = adapter2.resume();
  adapter2.stop();
  await assert.rejects(clip3, {name: 'AbortError'});
  element2.pending.shift().resolve();
  assert.equal(await resumeResolve, false);

  let deferred;
  const pendingStart = createMediaAdapter({resolveUrl: () => 'authorized:x',
    makeAudio: () => (deferred = new DeferredAudio())});
  const early = pendingStart.startClip('x');await tick();
  pendingStart.stop();deferred.resolvePlay();
  await assert.rejects(early, {name: 'AbortError'});
});
