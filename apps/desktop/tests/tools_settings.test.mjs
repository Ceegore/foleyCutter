// FFmpeg in Settings: what is shown, how a change is made, and that the
// renderer can neither name a path nor restart an app that has nothing to change.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createBridge} from '../main/bridge.mjs';
import {changeTools, toolsInfo} from '../main/lib/tools_setup.mjs';

const code = (c) => (e) => e?.code === c;

function bridgeWith(tools) {
  const log = [];
  const bridge = createBridge({
    client: {async call(method) { log.push(`engine ${method}`); return {}; }},
    dialogs: {async show() { log.push('dialog'); return {canceled: true, filePaths: []}; }},
    validateParams: () => {}, validateResult: () => {},
    compiled: {},
    registry: {async register() { throw new Error('unexpected'); }, revoke() {}, clear() {}, async handle() { return new Response(null, {status: 404}); }},
    ...(tools === undefined ? {} : {tools}),
  });
  return {bridge, log};
}

function provider(overrides = {}) {
  const log = [];
  return {
    log,
    info: async () => { log.push('info'); return {mode: 'installed', changeable: true, restart: false,
      ffmpeg: {path: 'C:\\ff\\ffmpeg.exe', version: 'ffmpeg version 8.1'}, ffprobe: {path: 'C:\\ff\\ffprobe.exe', version: ''}}; },
    choose: async () => { log.push('choose'); return {changed: true}; },
    restart: () => { log.push('restart'); },
    ...overrides,
  };
}

test('the bridge hands the FFmpeg information through and asks the engine nothing', async () => {
  const tools = provider();
  const {bridge, log} = bridgeWith(tools);
  const info = await bridge.dispatch({method: 'os.tools'});
  assert.equal(info.ffmpeg.path, 'C:\\ff\\ffmpeg.exe');
  assert.equal(info.changeable, true);
  assert.deepEqual(await bridge.dispatch({method: 'os.tools.choose'}), {changed: true});
  assert.deepEqual(await bridge.dispatch({method: 'os.restart'}), {ok: true});
  assert.deepEqual(tools.log, ['info', 'choose', 'restart']);
  assert.deepEqual(log, [], 'no engine call and no dialog of the bridge itself');
});

test('a path or anything else in the request is ignored: the folder is chosen in the main process', async () => {
  const seen = [];
  const tools = provider({choose: async (...args) => { seen.push(args); return {changed: false, reason: 'CANCELLED'}; }});
  const {bridge} = bridgeWith(tools);
  assert.deepEqual(
    await bridge.dispatch({method: 'os.tools.choose', params: {dir: 'C:\\evil'}, paths: ['C:\\evil'], dir: 'C:\\evil'}),
    {changed: false, reason: 'CANCELLED'});
  assert.deepEqual(seen, [[]], 'the provider is called without any argument from the renderer');
});

test('without a provider there is nothing to show, change or restart', async () => {
  for (const tools of [undefined, null, {}, {info: async () => ({})}, {info: async () => ({}), choose: async () => ({})}]) {
    const {bridge} = bridgeWith(tools);
    assert.equal(await bridge.dispatch({method: 'os.tools'}), null);
    await assert.rejects(bridge.dispatch({method: 'os.tools.choose'}), code('TOOLS_NOT_CHANGEABLE'));
    await assert.rejects(bridge.dispatch({method: 'os.restart'}), code('TOOLS_NOT_CHANGEABLE'));
  }
});

test('a frozen bridge still shows the FFmpeg in use but changes nothing', async () => {
  const tools = provider();
  const {bridge} = bridgeWith(tools);
  bridge.freeze('CONTROLLER_CLOSED');
  assert.equal((await bridge.dispatch({method: 'os.tools'})).mode, 'installed');
  await assert.rejects(bridge.dispatch({method: 'os.tools.choose'}), code('CONTROLLER_CLOSED'));
  assert.deepEqual(tools.log, ['info']);
});

test('toolsInfo reads path and version, without the copyright part of the version line', () => {
  const fs = (text) => ({readText: () => { if (text === null) throw new Error('ENOENT'); return text; }});
  const registered = JSON.stringify({schema_version: 1, registered_by: 'app', tools: {
    ffmpeg: {path: 'C:\\ff\\bin\\ffmpeg.exe', sha256: 'a'.repeat(64),
      version: 'ffmpeg version 8.1.2-full_build-www.gyan.dev Copyright (c) 2000-2026 the FFmpeg developers'},
    ffprobe: {path: 'C:\\ff\\bin\\ffprobe.exe', sha256: 'b'.repeat(64),
      version: 'ffprobe version 8.1.2-full_build-www.gyan.dev Copyright (c) 2007-2026 the FFmpeg developers'},
  }});
  assert.deepEqual(toolsInfo('x', fs(registered)), {
    ffmpeg: {path: 'C:\\ff\\bin\\ffmpeg.exe', version: 'ffmpeg version 8.1.2-full_build-www.gyan.dev'},
    ffprobe: {path: 'C:\\ff\\bin\\ffprobe.exe', version: 'ffprobe version 8.1.2-full_build-www.gyan.dev'},
  });
  // A checkout's configuration records no version; other tools in it are not shown.
  const checkout = JSON.stringify({tools: {
    python: {path: 'C:\\py\\python.exe', sha256: 'c'.repeat(64)},
    ffmpeg: {path: 'C:\\ff\\ffmpeg.exe', sha256: 'a'.repeat(64)},
    ffprobe: {path: 'C:\\ff\\ffprobe.exe', sha256: 'b'.repeat(64)},
  }});
  assert.deepEqual(toolsInfo('x', fs(checkout)), {
    ffmpeg: {path: 'C:\\ff\\ffmpeg.exe', version: ''}, ffprobe: {path: 'C:\\ff\\ffprobe.exe', version: ''}});
  for (const broken of [null, '{not json', 'null', '[]', '{"tools":null}', '{"tools":"x"}']) {
    assert.deepEqual(toolsInfo('x', fs(broken)), {ffmpeg: null, ffprobe: null}, String(broken));
  }
  assert.deepEqual(toolsInfo('x', fs('{"tools":{"ffmpeg":{"path":""},"ffprobe":{"path":5}}}')), {ffmpeg: null, ffprobe: null});
  const long = toolsInfo('x', fs(JSON.stringify({tools: {ffmpeg: {path: `C:\\${'p'.repeat(3000)}`, version: 'v'.repeat(500)}}})));
  assert.equal(long.ffmpeg.path.length, 1024);
  assert.equal(long.ffmpeg.version.length, 120);
});

test('changeTools: cancelled, wrong folder, refused files and success', async () => {
  const pair = {ffmpeg: 'D:\\new\\ffmpeg.exe', ffprobe: 'D:\\new\\ffprobe.exe'};
  const run = async ({dir, found, result}) => {
    const log = [];
    const out = await changeTools({
      pickFolder: async () => { log.push('pick'); return dir; },
      inFolder: (d) => { log.push(`inFolder ${d}`); return found; },
      register: async (p) => { log.push(`register ${p.ffmpeg}`); return result; },
    });
    return {out, log};
  };
  assert.deepEqual(await run({dir: null}), {out: {changed: false, reason: 'CANCELLED'}, log: ['pick']});
  assert.deepEqual(await run({dir: 'D:\\x', found: null}),
    {out: {changed: false, reason: 'NOT_IN_FOLDER'}, log: ['pick', 'inFolder D:\\x']});
  assert.deepEqual(await run({dir: 'D:\\new', found: pair, result: {ok: false, code: 'TOOLS_NOT_FFMPEG', message: 'no'}}),
    {out: {changed: false, reason: 'TOOLS_NOT_FFMPEG'}, log: ['pick', 'inFolder D:\\new', 'register D:\\new\\ffmpeg.exe']});
  assert.deepEqual((await run({dir: 'D:\\new', found: pair, result: {ok: true}})).out, {changed: true});
  // Whatever an engine call returns, only a plain code reaches the renderer.
  for (const result of [null, undefined, {}, {ok: false}, {ok: false, code: 'lower case <b>'}, {ok: false, code: 5}]) {
    assert.deepEqual((await run({dir: 'D:\\new', found: pair, result})).out, {changed: false, reason: 'TOOLS_SETUP_FAILED'});
  }
});
