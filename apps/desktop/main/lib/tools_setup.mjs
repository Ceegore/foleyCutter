// FFmpeg for an installed app.
//
// A checkout pins its tools in .local/tools.json during setup. An installed app
// has no such step and FFmpeg is not part of the package (it is somebody else's
// program under its own license), so the app looks for the user's copy at the
// first start, registers it through the engine, and asks for its folder when it
// finds none. The engine keeps checking afterwards that the registered files are
// still the same; when they are not, the user decides whether to use the new ones.
//
// Nothing here touches Electron: the caller hands in the file access, the search
// environment, the engine command and the dialogs.
import {readdirSync, readFileSync, statSync} from 'node:fs';
import {join, win32} from 'node:path';

const FFMPEG = 'ffmpeg.exe';
const FFPROBE = 'ffprobe.exe';
// Only this folder is searched when it is set (also the switch for tests).
export const DIR_ENV = 'FOLEY_FFMPEG_DIR';

function isFile(path) {
  try { return statSync(path).isFile(); } catch { return false; }
}

function listDir(path) {
  try { return readdirSync(path); } catch { return []; }
}

/** ffmpeg.exe and ffprobe.exe side by side in `dir` or in `dir\bin`. */
export function pairIn(dir, fs = {isFile}) {
  if (typeof dir !== 'string' || dir.length === 0 || !win32.isAbsolute(dir)) return null;
  for (const folder of [dir, join(dir, 'bin')]) {
    const ffmpeg = join(folder, FFMPEG);
    const ffprobe = join(folder, FFPROBE);
    if (fs.isFile(ffmpeg) && fs.isFile(ffprobe)) return {ffmpeg, ffprobe};
  }
  return null;
}

/** Folders worth looking at, most deliberate first. */
export function searchDirs({env = {}, installDir = null} = {}, fs = {listDir}) {
  const named = typeof env[DIR_ENV] === 'string' ? env[DIR_ENV].trim() : '';
  if (named) return [named];
  const out = [];
  const add = (dir) => { if (typeof dir === 'string' && dir.length > 0 && !out.includes(dir)) out.push(dir); };
  // A copy the user put next to the app.
  if (installDir) add(join(installDir, 'ffmpeg'));
  // What a terminal would find.
  for (const part of String(env.PATH ?? env.Path ?? '').split(';')) add(part.trim().replace(/^"|"$/g, ''));
  // winget keeps each package in its own folder; the shims in Links are on PATH
  // only for shells started after the installation.
  const local = env.LOCALAPPDATA;
  if (local) {
    add(join(local, 'Microsoft', 'WinGet', 'Links'));
    const packages = join(local, 'Microsoft', 'WinGet', 'Packages');
    for (const name of fs.listDir(packages).filter((n) => /ffmpeg/i.test(n)).sort().reverse()) {
      const pkg = join(packages, name);
      add(pkg);
      for (const sub of fs.listDir(pkg).sort().reverse()) add(join(pkg, sub));
    }
  }
  if (env.USERPROFILE) {
    add(join(env.USERPROFILE, 'scoop', 'shims'));
    add(join(env.USERPROFILE, 'ffmpeg'));
  }
  if (env.ProgramData) add(join(env.ProgramData, 'chocolatey', 'bin'));
  if (env.ProgramFiles) add(join(env.ProgramFiles, 'ffmpeg'));
  add(join(env.SystemDrive || 'C:', '\\', 'ffmpeg'));
  return out;
}

export function findFfmpeg(where = {}, fs = {isFile, listDir}) {
  for (const dir of searchDirs(where, fs)) {
    const pair = pairIn(dir, fs);
    if (pair) return pair;
  }
  return null;
}

/**
 * What the stored configuration is worth without reading the programs:
 * 'none' (never set up), 'gone' (a registered file is missing or the file is
 * unusable) or 'present'. Whether the files are still the same ones is the
 * engine's check.
 */
export function configState(path, fs = {isFile, readText: (p) => readFileSync(p, 'utf8')}) {
  let raw;
  try { raw = fs.readText(path); } catch { return {state: 'none', pair: null}; }
  let doc;
  try { doc = JSON.parse(raw); } catch { return {state: 'gone', pair: null}; }
  const tools = doc !== null && typeof doc === 'object' ? doc.tools : null;
  const at = (name) => (tools !== null && typeof tools === 'object' && tools[name] !== null
    && typeof tools[name] === 'object' && typeof tools[name].path === 'string' ? tools[name].path : null);
  const pair = {ffmpeg: at('ffmpeg'), ffprobe: at('ffprobe')};
  if (!pair.ffmpeg || !pair.ffprobe) return {state: 'gone', pair: null};
  if (!fs.isFile(pair.ffmpeg) || !fs.isFile(pair.ffprobe)) return {state: 'gone', pair};
  return {state: 'present', pair};
}

/**
 * Get a registered FFmpeg, talking to the user only when needed.
 *
 * kind: 'first' (never set up), 'gone' (the registered files are missing),
 *       'changed' (they are there but are not the registered ones; `registered`
 *       is that pair).
 * find(): a pair or null. inFolder(dir): a pair or null.
 * register(pair): {ok:true,...} or {ok:false, code, message}.
 * ui.changed(pair): 'use' | 'choose' | 'quit'.
 * ui.needed({kind, problem}): 'choose' | 'retry' | 'quit'.
 * ui.pickFolder(): a folder or null.
 * Returns the registration, or null when the user quits.
 */
export async function setupTools({kind, registered = null, find, inFolder, register, ui}) {
  let problem = null;
  const attempt = async (pair) => {
    const result = await register(pair);
    if (result && result.ok === true) return result;
    problem = {code: result?.code ?? 'TOOLS_SETUP_FAILED', message: result?.message ?? '', pair};
    return null;
  };
  const choose = async () => {
    const dir = await ui.pickFolder();
    if (!dir) return undefined;                    // dialog closed: ask again
    const pair = inFolder(dir);
    if (!pair) { problem = {code: 'NOT_IN_FOLDER', dir}; return null; }
    return attempt(pair);
  };

  if (kind === 'changed' && registered) {
    const answer = await ui.changed(registered);
    if (answer === 'quit') return null;
    if (answer === 'use') {
      const done = await attempt(registered);
      if (done) return done;
    } else {
      const done = await choose();
      if (done) return done;
    }
  } else {
    // No question as long as there is exactly one sensible answer.
    const pair = find();
    if (pair) {
      const done = await attempt(pair);
      if (done) return done;
    }
  }
  for (;;) {
    const answer = await ui.needed({kind, problem});
    if (answer === 'quit') return null;
    if (answer === 'retry') {
      const pair = find();
      if (!pair) { problem = {code: 'NOT_FOUND'}; continue; }
      const done = await attempt(pair);
      if (done) return done;
      continue;
    }
    const done = await choose();
    if (done) return done;
  }
}

/**
 * Start the engine of an installed app, setting FFmpeg up before and repairing
 * it after a failed start, at most `maxRepairs` times.
 *
 * startEngine(): resolves with the hello answer, rejects when the engine does
 * not come up. stopEngine(): discards the failed engine process.
 * check(): the engine's verdict on the stored configuration, {ok} or {ok:false, code}.
 * state(): configState of the stored configuration.
 * setup({kind, registered}): setupTools with the caller's dialogs.
 * Returns the hello answer, or null when the user quits.
 */
export async function connectWithTools({startEngine, stopEngine, check, state, setup, maxRepairs = 3}) {
  const before = state();
  if (before.state !== 'present') {
    const done = await setup({kind: before.state === 'none' ? 'first' : 'gone', registered: null});
    if (!done) return null;
  }
  for (let repairs = 0; ; repairs += 1) {
    try {
      return await startEngine();
    } catch (error) {
      await stopEngine();
      if (repairs >= maxRepairs) throw error;
      const verdict = await check();
      // The tools are fine: the engine failed for another reason.
      if (verdict && verdict.ok === true) throw error;
      const now = state();
      const changed = verdict?.code === 'TOOLS_HASH_MISMATCH' && now.state === 'present';
      const done = await setup({
        kind: changed ? 'changed' : (now.state === 'none' ? 'first' : 'gone'),
        registered: changed ? now.pair : null,
      });
      if (!done) return null;
    }
  }
}

/**
 * What Settings shows about the FFmpeg in use: path and, where the
 * configuration records it, the version line of both programs.
 */
export function toolsInfo(path, fs = {readText: (p) => readFileSync(p, 'utf8')}) {
  const one = (entry) => {
    if (entry === null || typeof entry !== 'object' || typeof entry.path !== 'string' || !entry.path) return null;
    // "ffmpeg version 8.1 ... Copyright (c) ..." -> without the copyright part.
    const version = typeof entry.version === 'string'
      ? entry.version.replace(/\s+Copyright\b.*$/i, '').trim().slice(0, 120) : '';
    return {path: entry.path.slice(0, 1024), version};
  };
  let tools = null;
  try { tools = JSON.parse(fs.readText(path))?.tools ?? null; } catch { tools = null; }
  if (tools === null || typeof tools !== 'object') return {ffmpeg: null, ffprobe: null};
  return {ffmpeg: one(tools.ffmpeg), ffprobe: one(tools.ffprobe)};
}

/**
 * A change of FFmpeg from Settings. The running engine keeps the FFmpeg it
 * started with; the new one applies after a restart.
 *
 * pickFolder(): a folder or null. inFolder(dir): a pair or null.
 * register(pair): {ok:true} or {ok:false, code}.
 * Returns {changed:true} or {changed:false, reason} with the reason
 * 'CANCELLED', 'NOT_IN_FOLDER' or the engine's code.
 */
export async function changeTools({pickFolder, inFolder, register}) {
  const dir = await pickFolder();
  if (!dir) return {changed: false, reason: 'CANCELLED'};
  const pair = inFolder(dir);
  if (!pair) return {changed: false, reason: 'NOT_IN_FOLDER'};
  const result = await register(pair);
  if (result && result.ok === true) return {changed: true};
  const code = typeof result?.code === 'string' && /^[A-Z0-9_]{1,80}$/.test(result.code) ? result.code : 'TOOLS_SETUP_FAILED';
  return {changed: false, reason: code};
}

/** The last JSON line a `foley_engine tools ...` call printed. */
export function parseToolsOutput(stdout) {
  const lines = String(stdout ?? '').split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  for (let i = lines.length - 1; i >= 0; i -= 1) {
    try {
      const doc = JSON.parse(lines[i]);
      if (doc !== null && typeof doc === 'object' && typeof doc.ok === 'boolean') {
        return doc.ok ? doc : {
          ok: false,
          code: typeof doc.code === 'string' ? doc.code : 'TOOLS_SETUP_FAILED',
          message: typeof doc.message === 'string' ? doc.message : '',
        };
      }
    } catch { /* not the answer line */ }
  }
  return {ok: false, code: 'ENGINE_UNAVAILABLE', message: ''};
}
