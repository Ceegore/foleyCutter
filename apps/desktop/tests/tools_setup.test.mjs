// FFmpeg for an installed app: where it is looked for, when the user is asked,
// and what happens when the registered files are gone or have changed.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {
  DIR_ENV, configState, connectWithTools, findFfmpeg, pairIn, parseToolsOutput, searchDirs, setupTools,
} from '../main/lib/tools_setup.mjs';

const filesFs = (files, dirs = {}) => ({
  isFile: (p) => files.includes(p),
  listDir: (p) => dirs[p] ?? [],
});
const pairAt = (dir) => ({ffmpeg: `${dir}\\ffmpeg.exe`, ffprobe: `${dir}\\ffprobe.exe`});
const both = (dir) => Object.values(pairAt(dir));

test('pairIn accepts the folder itself or its bin folder, and only both programs together', () => {
  assert.deepEqual(pairIn('C:\\ff', filesFs(both('C:\\ff'))), pairAt('C:\\ff'));
  assert.deepEqual(pairIn('C:\\ff', filesFs(both('C:\\ff\\bin'))), pairAt('C:\\ff\\bin'));
  assert.equal(pairIn('C:\\ff', filesFs(['C:\\ff\\ffmpeg.exe'])), null);
  assert.equal(pairIn('C:\\ff', filesFs(['C:\\ff\\ffmpeg.exe', 'C:\\ff\\bin\\ffprobe.exe'])), null);
  assert.equal(pairIn('ff', filesFs(both('ff'))), null, 'a relative folder is never used');
  assert.equal(pairIn('', filesFs([])), null);
  assert.equal(pairIn(null, filesFs([])), null);
});

test('searchDirs: a named folder is the only one searched', () => {
  const env = {[DIR_ENV]: ' D:\\tools\\ffmpeg ', PATH: 'C:\\a;C:\\b', LOCALAPPDATA: 'C:\\L'};
  assert.deepEqual(searchDirs({env, installDir: 'C:\\app'}, filesFs([])), ['D:\\tools\\ffmpeg']);
});

test('searchDirs: next to the app, then PATH, then winget newest first, then common places', () => {
  const env = {
    PATH: 'C:\\Windows;"C:\\quoted dir"; C:\\Windows ;;C:\\tools',
    LOCALAPPDATA: 'C:\\L', USERPROFILE: 'C:\\U', ProgramData: 'C:\\PD', ProgramFiles: 'C:\\PF', SystemDrive: 'D:',
  };
  const packages = 'C:\\L\\Microsoft\\WinGet\\Packages';
  const fs = filesFs([], {
    [packages]: ['Other.Tool_x', 'Gyan.FFmpeg_a', 'BtbN.FFmpeg.GPL_b'],
    [`${packages}\\Gyan.FFmpeg_a`]: ['ffmpeg-7.1-full_build', 'ffmpeg-8.1-full_build'],
    [`${packages}\\BtbN.FFmpeg.GPL_b`]: ['build'],
  });
  assert.deepEqual(searchDirs({env, installDir: 'C:\\app'}, fs), [
    'C:\\app\\ffmpeg',
    'C:\\Windows', 'C:\\quoted dir', 'C:\\tools',
    'C:\\L\\Microsoft\\WinGet\\Links',
    `${packages}\\Gyan.FFmpeg_a`,
    `${packages}\\Gyan.FFmpeg_a\\ffmpeg-8.1-full_build`,
    `${packages}\\Gyan.FFmpeg_a\\ffmpeg-7.1-full_build`,
    `${packages}\\BtbN.FFmpeg.GPL_b`,
    `${packages}\\BtbN.FFmpeg.GPL_b\\build`,
    'C:\\U\\scoop\\shims', 'C:\\U\\ffmpeg',
    'C:\\PD\\chocolatey\\bin',
    'C:\\PF\\ffmpeg',
    'D:\\ffmpeg',
  ]);
  assert.deepEqual(searchDirs({}, fs), ['C:\\ffmpeg']);
});

test('findFfmpeg returns the first folder that holds both programs', () => {
  const env = {PATH: 'C:\\one;C:\\two;C:\\three'};
  assert.deepEqual(
    findFfmpeg({env}, filesFs(['C:\\one\\ffmpeg.exe', ...both('C:\\two\\bin'), ...both('C:\\three')])),
    pairAt('C:\\two\\bin'));
  assert.equal(findFfmpeg({env}, filesFs([])), null);
  // The copy next to the app wins over PATH.
  assert.deepEqual(
    findFfmpeg({env, installDir: 'C:\\app'}, filesFs([...both('C:\\app\\ffmpeg'), ...both('C:\\three')])),
    pairAt('C:\\app\\ffmpeg'));
  // A named folder that is empty finds nothing, even though PATH has one.
  assert.equal(findFfmpeg({env: {...env, [DIR_ENV]: 'C:\\empty'}}, filesFs(both('C:\\three'))), null);
});

test('configState: never set up, unusable, or present', () => {
  const pair = pairAt('C:\\ff');
  const doc = JSON.stringify({schema_version: 1, tools: {
    ffmpeg: {path: pair.ffmpeg, sha256: 'a'.repeat(64)}, ffprobe: {path: pair.ffprobe, sha256: 'b'.repeat(64)}}});
  const fs = (text, files) => ({
    readText: () => { if (text === null) throw new Error('ENOENT'); return text; },
    isFile: (p) => files.includes(p),
  });
  assert.deepEqual(configState('x', fs(null, [])), {state: 'none', pair: null});
  assert.deepEqual(configState('x', fs('{not json', [])), {state: 'gone', pair: null});
  assert.deepEqual(configState('x', fs('null', [])), {state: 'gone', pair: null});
  assert.deepEqual(configState('x', fs('{"tools":{"ffmpeg":{"path":"C:\\\\ff\\\\ffmpeg.exe"}}}', both('C:\\ff'))),
    {state: 'gone', pair: null});
  assert.deepEqual(configState('x', fs(doc, [pair.ffmpeg])), {state: 'gone', pair});
  assert.deepEqual(configState('x', fs(doc, both('C:\\ff'))), {state: 'present', pair});
});

// --- the conversation -------------------------------------------------------

function scripted({found = [], folders = {}, registers = [], needed = [], changed = [], picks = []} = {}) {
  const log = [];
  const next = (list, name) => {
    assert.ok(list.length > 0, `unexpected ${name}`);
    return list.shift();
  };
  return {
    log,
    find: () => { log.push('find'); return found.length ? found.shift() : null; },
    inFolder: (dir) => { log.push(`inFolder ${dir}`); return folders[dir] ?? null; },
    register: async (pair) => { log.push(`register ${pair.ffmpeg}`); return next(registers, 'register'); },
    ui: {
      needed: async ({kind, problem}) => {
        log.push(`needed ${kind} ${problem?.code ?? '-'}`);
        return next(needed, 'needed dialog');
      },
      changed: async (pair) => { log.push(`changed ${pair.ffmpeg}`); return next(changed, 'changed dialog'); },
      pickFolder: async () => { log.push('pick'); return next(picks, 'folder dialog'); },
    },
  };
}
const OK = {ok: true, tools: {}};

test('first start with FFmpeg installed: registered without a single question', async () => {
  const s = scripted({found: [pairAt('C:\\ff')], registers: [OK]});
  assert.equal(await setupTools({kind: 'first', ...s}), OK);
  assert.deepEqual(s.log, ['find', 'register C:\\ff\\ffmpeg.exe']);
});

test('first start without FFmpeg: the user picks the folder', async () => {
  const s = scripted({needed: ['choose'], picks: ['D:\\dl\\ffmpeg'], folders: {'D:\\dl\\ffmpeg': pairAt('D:\\dl\\ffmpeg\\bin')},
    registers: [OK]});
  assert.equal(await setupTools({kind: 'first', ...s}), OK);
  assert.deepEqual(s.log, ['find', 'needed first -', 'pick', 'inFolder D:\\dl\\ffmpeg',
    'register D:\\dl\\ffmpeg\\bin\\ffmpeg.exe']);
});

test('a folder without the programs, a closed dialog and a refused file are each explained and asked again', async () => {
  const s = scripted({
    needed: ['choose', 'choose', 'choose', 'choose'],
    picks: ['D:\\wrong', null, 'D:\\broken', 'D:\\good'],
    folders: {'D:\\broken': pairAt('D:\\broken'), 'D:\\good': pairAt('D:\\good')},
    registers: [{ok: false, code: 'TOOLS_NOT_FFMPEG', message: 'ffmpeg.exe is not ffmpeg'}, OK],
  });
  assert.equal(await setupTools({kind: 'first', ...s}), OK);
  assert.deepEqual(s.log, [
    'find', 'needed first -',
    'pick', 'inFolder D:\\wrong', 'needed first NOT_IN_FOLDER',
    'pick', 'needed first NOT_IN_FOLDER',
    'pick', 'inFolder D:\\broken', 'register D:\\broken\\ffmpeg.exe', 'needed first TOOLS_NOT_FFMPEG',
    'pick', 'inFolder D:\\good', 'register D:\\good\\ffmpeg.exe',
  ]);
});

test('"Search again" after installing FFmpeg finds it', async () => {
  const s = scripted({found: [null, null, pairAt('C:\\new')], needed: ['retry', 'retry'], registers: [OK]});
  assert.equal(await setupTools({kind: 'gone', ...s}), OK);
  assert.deepEqual(s.log, ['find', 'needed gone -', 'find', 'needed gone NOT_FOUND', 'find', 'register C:\\new\\ffmpeg.exe']);
});

test('an automatically found FFmpeg that is refused leads to the question, not to a loop', async () => {
  const s = scripted({found: [pairAt('C:\\bad')], registers: [{ok: false, code: 'TOOLS_NOT_FFMPEG'}], needed: ['quit']});
  assert.equal(await setupTools({kind: 'first', ...s}), null);
  assert.deepEqual(s.log, ['find', 'register C:\\bad\\ffmpeg.exe', 'needed first TOOLS_NOT_FFMPEG']);
});

test('quitting returns nothing and registers nothing', async () => {
  const s = scripted({needed: ['quit']});
  assert.equal(await setupTools({kind: 'first', ...s}), null);
  assert.deepEqual(s.log, ['find', 'needed first -']);
});

test('changed FFmpeg: nothing is searched or registered before the user answers', async () => {
  const registered = pairAt('C:\\ff');
  const use = scripted({changed: ['use'], registers: [OK]});
  assert.equal(await setupTools({kind: 'changed', registered, ...use}), OK);
  assert.deepEqual(use.log, ['changed C:\\ff\\ffmpeg.exe', 'register C:\\ff\\ffmpeg.exe']);

  const quit = scripted({changed: ['quit']});
  assert.equal(await setupTools({kind: 'changed', registered, ...quit}), null);
  assert.deepEqual(quit.log, ['changed C:\\ff\\ffmpeg.exe']);

  const other = scripted({changed: ['choose'], picks: ['D:\\other'], folders: {'D:\\other': pairAt('D:\\other')}, registers: [OK]});
  assert.equal(await setupTools({kind: 'changed', registered, ...other}), OK);
  assert.deepEqual(other.log, ['changed C:\\ff\\ffmpeg.exe', 'pick', 'inFolder D:\\other', 'register D:\\other\\ffmpeg.exe']);

  const failing = scripted({changed: ['use'], registers: [{ok: false, code: 'TOOLS_MISSING'}], needed: ['quit']});
  assert.equal(await setupTools({kind: 'changed', registered, ...failing}), null);
  assert.deepEqual(failing.log, ['changed C:\\ff\\ffmpeg.exe', 'register C:\\ff\\ffmpeg.exe', 'needed changed TOOLS_MISSING']);
});

// --- starting the engine ----------------------------------------------------

function engine({starts, states, checks = [], setups = []}) {
  const log = [];
  const take = (list, name) => {
    assert.ok(list.length > 0, `unexpected ${name}`);
    return list.shift();
  };
  return {
    log,
    startEngine: async () => {
      log.push('start');
      const r = take(starts, 'start');
      if (r instanceof Error) throw r;
      return r;
    },
    stopEngine: async () => { log.push('stop'); },
    check: async () => { log.push('check'); return take(checks, 'check'); },
    state: () => take(states, 'state'),
    setup: async ({kind, registered}) => {
      log.push(`setup ${kind}${registered ? ` ${registered.ffmpeg}` : ''}`);
      return take(setups, 'setup');
    },
  };
}
const HELLO = {protocol_version: 1};
const present = {state: 'present', pair: pairAt('C:\\ff')};

test('a normal start asks nothing and checks nothing', async () => {
  const e = engine({starts: [HELLO], states: [present]});
  assert.equal(await connectWithTools(e), HELLO);
  assert.deepEqual(e.log, ['start']);
});

test('the first start sets FFmpeg up before the engine is started', async () => {
  const e = engine({starts: [HELLO], states: [{state: 'none', pair: null}], setups: [OK]});
  assert.equal(await connectWithTools(e), HELLO);
  assert.deepEqual(e.log, ['setup first', 'start']);
});

test('registered files that are gone are set up again before the start', async () => {
  const e = engine({starts: [HELLO], states: [{state: 'gone', pair: pairAt('C:\\old')}], setups: [OK]});
  assert.equal(await connectWithTools(e), HELLO);
  assert.deepEqual(e.log, ['setup gone', 'start']);
});

test('quitting the setup ends without starting the engine', async () => {
  const e = engine({starts: [], states: [{state: 'none', pair: null}], setups: [null]});
  assert.equal(await connectWithTools(e), null);
  assert.deepEqual(e.log, ['setup first']);
});

test('an updated FFmpeg is noticed by the engine and confirmed by the user', async () => {
  const e = engine({
    starts: [new Error('CONTROLLER_CLOSED'), HELLO], states: [present, present],
    checks: [{ok: false, code: 'TOOLS_HASH_MISMATCH'}], setups: [OK],
  });
  assert.equal(await connectWithTools(e), HELLO);
  assert.deepEqual(e.log, ['start', 'stop', 'check', 'setup changed C:\\ff\\ffmpeg.exe', 'start']);
});

test('a start failure that has nothing to do with the tools is passed on unchanged', async () => {
  const boom = new Error('PROTOCOL_ERROR');
  const e = engine({starts: [boom], states: [present], checks: [{ok: true}]});
  await assert.rejects(connectWithTools(e), (err) => err === boom);
  assert.deepEqual(e.log, ['start', 'stop', 'check']);
});

test('files that vanish between check and start lead to the setup, and quitting there ends the app', async () => {
  const e = engine({
    starts: [new Error('CONTROLLER_CLOSED')], states: [present, {state: 'gone', pair: pairAt('C:\\ff')}],
    checks: [{ok: false, code: 'TOOLS_MISSING'}], setups: [null],
  });
  assert.equal(await connectWithTools(e), null);
  assert.deepEqual(e.log, ['start', 'stop', 'check', 'setup gone']);
});

test('repairs are bounded: a start that keeps failing is reported, not retried for ever', async () => {
  const fail = () => new Error('CONTROLLER_CLOSED');
  const e = engine({
    starts: [fail(), fail(), fail()], states: [present, present, present],
    checks: [{ok: false, code: 'TOOLS_HASH_MISMATCH'}, {ok: false, code: 'TOOLS_HASH_MISMATCH'}],
    setups: [OK, OK],
  });
  await assert.rejects(connectWithTools({...e, maxRepairs: 2}), /CONTROLLER_CLOSED/);
  assert.deepEqual(e.log.filter((l) => l === 'start').length, 3);
  assert.deepEqual(e.log.filter((l) => l === 'stop').length, 3);
});

test('parseToolsOutput reads the last JSON line and never trusts anything else', () => {
  assert.deepEqual(parseToolsOutput('{"ok": true, "tools": {"ffmpeg": {"path": "x"}}}\r\n'),
    {ok: true, tools: {ffmpeg: {path: 'x'}}});
  assert.deepEqual(parseToolsOutput('warning: something\n{"ok": false, "code": "TOOLS_NOT_FFMPEG", "message": "no"}\n'),
    {ok: false, code: 'TOOLS_NOT_FFMPEG', message: 'no'});
  assert.deepEqual(parseToolsOutput('{"ok": false}'), {ok: false, code: 'TOOLS_SETUP_FAILED', message: ''});
  for (const junk of ['', null, undefined, 'Traceback (most recent call last):', '{"ok": "yes"}', '[1,2]', '{broken']) {
    assert.deepEqual(parseToolsOutput(junk), {ok: false, code: 'ENGINE_UNAVAILABLE', message: ''}, String(junk));
  }
});
