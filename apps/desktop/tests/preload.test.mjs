import {test} from 'node:test';
import assert from 'node:assert/strict';
import Module from 'node:module';
import {createRequire} from 'node:module';

let api;
let invocations = [];
let invokeImpl = async () => ({ok: true, value: null});
let pathImpl = () => '';

const originalLoad = Module._load;
let exposedName;
const fakeElectron = {
  contextBridge: {
    exposeInMainWorld(name, value) {
      exposedName = name;
      api = value;
    },
  },
  ipcRenderer: {
    invoke(channel, body) {
      invocations.push({channel, body});
      return invokeImpl(channel, body);
    },
  },
  webUtils: {getPathForFile(file) { return pathImpl(file); }},
};
const loadPreload = () => {
  const require = createRequire(import.meta.url);
  delete require.cache[require.resolve('../preload/index.cjs')];
  require('../preload/index.cjs');
};
Module._load = function (request, parent, isMain) {
  if (request === 'electron') return fakeElectron;
  return originalLoad.call(this, request, parent, isMain);
};
try {
  loadPreload();
} finally {
  Module._load = originalLoad;
}

const code = (name) => (e) => e.code === name;
const setInvoke = (fn) => {invokeImpl = fn;};
const setPath = (fn) => {pathImpl = fn;};
const token = 'a'.repeat(64);

test('preload exposes a frozen studio API only', () => {
  assert.equal(exposedName, 'studio');
  assert.equal(typeof api.call, 'function');
  assert.equal(typeof api.choose, 'function');
  assert.equal(typeof api.drop, 'function');
  assert.equal(typeof api.media, 'function');
  assert.ok(Object.isFrozen(api));
});

test('language of the window is read once from its arguments', async () => {
  assert.equal(api.lang, 'en');
  const first = api;
  Module._load = function (request, parent, isMain) {
    return request === 'electron' ? fakeElectron : originalLoad.call(this, request, parent, isMain);
  };
  try {
    for (const [arg, lang] of [['--foley-lang=de', 'de'], ['--foley-lang=en', 'en'], ['--foley-lang=xx', 'en']]) {
      process.argv.push(arg);
      try {loadPreload();} finally {process.argv.pop();}
      assert.equal(api.lang, lang);
    }
  } finally {
    Module._load = originalLoad;
    api = first;
  }
  setInvoke(async () => ({ok: true, value: {lang: 'de', engine: true}}));
  assert.deepEqual(await api.call('ui.language', {lang: 'de'}), {lang: 'de', engine: true});
});

test('call validates method and params and unwraps IPC results', async () => {
  setInvoke(async () => ({ok: true, value: {ok: 1}}));
  assert.deepEqual(await api.call('hello', {x: 1}), {ok: 1});
  assert.deepEqual(await api.call('hello', null), {ok: 1});
  assert.equal(invocations.find((i) => i.body.method === 'hello').body.params.x, 1);
  await assert.rejects(() => api.call('bad.method', {}), code('BAD_METHOD'));
  await assert.rejects(() => api.call(5, {}), code('BAD_METHOD'));
  for (const bad of [[], new Date(), 'x', 1, true]) {
    await assert.rejects(() => api.call('hello', bad), code('BAD_ARGS'));
  }
  assert.deepEqual(await api.call('hello', Object.create(null)), {ok: 1});
  setInvoke(async () => ({ok: false, code: 'E_DENIED'}));
  await assert.rejects(() => api.call('hello'), code('E_DENIED'));
  for (const res of [{ok: false, code: 'bad-code'}, {ok: false}, null, {}]) {
    setInvoke(async () => res);
    await assert.rejects(() => api.call('hello'), code('INTERNAL_ERROR'));
  }
  setInvoke(async () => {throw new Error('pipe');});
  await assert.rejects(() => api.call('hello'), code('IPC_FAILED'));
});

test('choose validates kind and result envelopes', async () => {
  await assert.rejects(() => api.choose('bad'), code('BAD_KIND'));
  for (const res of [{ok: true, value: null}, {ok: true, value: undefined}]) {
    setInvoke(async () => res);
    assert.equal(await api.choose('open'), null);
  }
  setInvoke(async () => ({ok: true, value: {token, names: ['a']}}));
  const selected = await api.choose('folder');
  assert.equal(selected.token, token);
  assert.deepEqual(selected.names, ['a']);
  assert.notEqual(selected.names, invocations.at(-1).body.names);
  for (const value of [1, {token: 'bad', names: []}, {token, names: 'x'},
                       {token, names: [1]}, {token, names: ['']},
                       {token, names: ['x'.repeat(512)]},
                       {token: [...Array(257)].map(() => 'a')}]) {
    setInvoke(async () => ({ok: true, value}));
    await assert.rejects(() => api.choose('create'),
      e => e.code === 'BAD_OS_RESULT' || e.code === 'BAD_TOKEN'
        || e.code === 'BAD_ARGS');
  }
  setInvoke(async () => null);
  await assert.rejects(() => api.choose('target'), code('INTERNAL_ERROR'));
  setInvoke(async () => ({ok: false, code: 'E_CHOOSE'}));
  await assert.rejects(() => api.choose('target'), code('E_CHOOSE'));
  setInvoke(async () => {throw new Error('pipe');});
  await assert.rejects(() => api.choose('create'), code('IPC_FAILED'));
});

test('drop checks File objects, paths and IPC results', async () => {
  for (const bad of ['x', []]) {
    await assert.rejects(() => api.drop(bad), code('BAD_DROP'));
  }
  await assert.rejects(() => api.drop([...Array(501)].map(() => new File(['x'], 'a.wav'))),
    code('TOO_MANY_FILES'));
  for (const bad of ['x', 1, null, {}]) {
    await assert.rejects(() => api.drop([bad]), code('BAD_DROP'));
  }
  const file = new File(['x'], 'a.wav');
  setPath(() => {throw new Error('gone');});
  await assert.rejects(() => api.drop([file]), code('DROP_EMPTY_PATH'));
  for (const p of ['', 'a\0b', null, 1]) {
    setPath(() => p);
    await assert.rejects(() => api.drop([file]), code('DROP_EMPTY_PATH'));
  }
  setPath(() => 'C:\\work\\a.wav');
  setInvoke(async () => ({ok: true, value: {token, names: ['a.wav']}}));
  const dropped = await api.drop([file]);
  assert.equal(dropped.token, token);
  assert.deepEqual(dropped.names, ['a.wav']);
  assert.equal(dropped.kind, 'files');
  assert.equal(invocations.at(-1).body.paths[0], 'C:\\work\\a.wav');
  const many = Array.from({length: 500}, (_, i) => `f${i}.wav`);
  setInvoke(async () => ({ok: true, value: {token, names: many, kind: 'folder'}}));
  const five = await api.drop(many.map((n) => new File(['x'], n)));
  assert.equal(five.names.length, 500);
  assert.equal(five.kind, 'folder');
  assert.equal((await api.choose('files')).names.length, 500);
  setInvoke(async () => ({ok: false, code: 'E_DROP'}));
  await assert.rejects(() => api.drop([file]), code('E_DROP'));
  setInvoke(async () => ({ok: true, value: {token: 'bad', names: []}}));
  await assert.rejects(() => api.drop([file]), code('BAD_TOKEN'));
  setInvoke(async () => ({ok: true, value: {token, names: 'x'}}));
  await assert.rejects(() => api.drop([file]), code('BAD_ARGS'));
  setInvoke(async () => null);
  await assert.rejects(() => api.drop([file]), code('INTERNAL_ERROR'));
  setInvoke(async () => {throw new Error('pipe');});
  await assert.rejects(() => api.drop([file]), code('IPC_FAILED'));
});

test('media validates artifact ids and returned URLs', async () => {
  for (const bad of ['', 'a/b', 'a b', 'x'.repeat(201), 1, null]) {
    await assert.rejects(() => api.media(bad), code('BAD_ARTIFACT_ID'));
  }
  const good = `foley://media/asset/${token}`;
  setInvoke(async () => ({ok: true, value: {url: good}}));
  assert.equal(await api.media('art-1'), good);
  for (const value of [null, {}, {url: 1}, {url: 'x'.repeat(513)},
                       {url: 'not-a-url'}, {url: 'http://media/asset/' + token},
                       {url: 'foley://other/asset/' + token},
                       {url: good + '?x=1'}, {url: good + '#x'},
                       {url: 'foley://u:p@media/asset/' + token},
                       {url: 'foley://media/other/' + token}]) {
    setInvoke(async () => ({ok: true, value}));
    await assert.rejects(() => api.media('art-1'), code('BAD_MEDIA_URL'));
  }
  setInvoke(async () => ({ok: false, code: 'E_MEDIA'}));
  await assert.rejects(() => api.media('art-1'), code('E_MEDIA'));
  setInvoke(async () => {throw new Error('pipe');});
  await assert.rejects(() => api.media('art-1'), code('IPC_FAILED'));
});

test('recent projects, export memory and progress are typed', async () => {
  setInvoke(async () => ({ok: true, value: [{id: token, name: 'P', folder: 'D:\\p', extra: 1}]}));
  assert.deepEqual(await api.recent(), [{id: token, name: 'P', folder: 'D:\\p'}]);
  assert.deepEqual(await api.forgetRecent(token), [{id: token, name: 'P', folder: 'D:\\p'}]);
  setInvoke(async () => ({ok: true, value: {}}));
  await assert.rejects(() => api.recent(), code('BAD_OS_RESULT'));
  await assert.rejects(() => api.openRecent('D:\\p'), code('BAD_TOKEN'));
  await assert.rejects(() => api.forgetRecent(1), code('BAD_TOKEN'));
  setInvoke(async () => ({ok: true, value: {token, names: ['p']}}));
  assert.deepEqual(await api.openRecent(token), {token, names: ['p']});
  setInvoke(async () => ({ok: true, value: {kind: 'zip', target: {token, names: ['t']}, work: null}}));
  assert.deepEqual(await api.exportMemory(), {kind: 'zip', target: {token, names: ['t']}, work: null});
  setInvoke(async () => ({ok: true, value: {done: 1, total: 2}}));
  assert.deepEqual(await api.importProgress(), {done: 1, total: 2});
  setInvoke(async () => ({ok: true, value: null}));
  assert.equal(await api.exportMemory(), null);
  assert.equal(await api.importProgress(), null);
});

test('engine message travels behind the code, details stay on the error', async () => {
  setInvoke(async () => ({ok: false, code: 'NAME_CONFLICT', message: 'Der Name ist vergeben.', details: {name: 'a'}}));
  for (const run of [() => api.call('hello'), () => api.choose('open'), () => api.drop([new File(['x'], 'a.wav')])]) {
    setPath(() => 'C:\\a.wav');
    await assert.rejects(run, (e) => e.code === 'NAME_CONFLICT'
      && e.message === 'NAME_CONFLICT: Der Name ist vergeben.' && e.details.name === 'a');
  }
  setInvoke(async () => ({ok: false, code: 'bad code', message: 'x'}));
  await assert.rejects(() => api.call('hello'), (e) => e.message === 'INTERNAL_ERROR');
});

test('FFmpeg settings: information, change and restart are typed and take no arguments', async () => {
  const bodies = [];
  setInvoke(async (_channel, body) => {
    bodies.push(body);
    return {ok: true, value: {mode: 'installed', changeable: true, restart: 'yes', extra: 1,
      ffmpeg: {path: 'C:\\ff\\ffmpeg.exe', version: 'ffmpeg version 8.1', sha256: 'x'}, ffprobe: null}};
  });
  assert.deepEqual(await api.tools('C:\\other'), {mode: 'installed', changeable: true, restart: false,
    ffmpeg: {path: 'C:\\ff\\ffmpeg.exe', version: 'ffmpeg version 8.1'}, ffprobe: null});
  assert.deepEqual(bodies.at(-1), {method: 'os.tools'});

  setInvoke(async () => ({ok: true, value: {mode: 'something', changeable: 1, ffmpeg: {path: 'p'.repeat(2000), version: 5}}}));
  const cut = await api.tools();
  assert.equal(cut.mode, 'checkout');
  assert.equal(cut.changeable, false);
  assert.equal(cut.ffmpeg.path.length, 1024);
  assert.equal(cut.ffmpeg.version, '');
  setInvoke(async () => ({ok: true, value: null}));
  assert.equal(await api.tools(), null);
  setInvoke(async () => ({ok: true, value: {ffmpeg: {path: 7}}}));
  await assert.rejects(() => api.tools(), code('BAD_OS_RESULT'));

  setInvoke(async (_channel, body) => { bodies.push(body); return {ok: true, value: {changed: true, reason: 'X'}}; });
  assert.deepEqual(await api.chooseTools('C:\\evil'), {changed: true, reason: ''});
  assert.deepEqual(bodies.at(-1), {method: 'os.tools.choose'});
  setInvoke(async () => ({ok: true, value: {changed: false, reason: 'NOT_IN_FOLDER'}}));
  assert.deepEqual(await api.chooseTools(), {changed: false, reason: 'NOT_IN_FOLDER'});
  setInvoke(async () => ({ok: true, value: {changed: 'true', reason: '<script>'}}));
  assert.deepEqual(await api.chooseTools(), {changed: false, reason: 'TOOLS_SETUP_FAILED'});
  setInvoke(async () => ({ok: true, value: null}));
  await assert.rejects(() => api.chooseTools(), code('BAD_OS_RESULT'));

  setInvoke(async (_channel, body) => { bodies.push(body); return {ok: true, value: {ok: true}}; });
  assert.equal(await api.restart('now'), undefined);
  assert.deepEqual(bodies.at(-1), {method: 'os.restart'});
  setInvoke(async () => ({ok: false, code: 'TOOLS_NOT_CHANGEABLE'}));
  await assert.rejects(() => api.restart(), code('TOOLS_NOT_CHANGEABLE'));
});
