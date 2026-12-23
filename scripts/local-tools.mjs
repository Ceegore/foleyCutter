// P0a Tool-Verifikation (shared, synchron, ohne Installation).
//
// Prüft repo/.local/tools.json (Schema: {"tools":{name:{path,sha256}}})
// gegen reale Dateien. Liefert {name: absoluterPfad} oder wirft.
// Kein Download, kein PATH-Fallback, keine Shell-Expansion.
//
// CLI:
//   node scripts/local-tools.mjs verify                 # prüft alle Pins
//   node scripts/local-tools.mjs show                   # gibt Map aus
//   node scripts/local-tools.mjs run-python -- <args...>  # startet gepinnte Python
//   node scripts/local-tools.mjs run-electron -- <args...># startet gepinntes Electron
//
// Exportierte Funktion loadTools(root): synchron, wirft `ToolError`
// bei ungeklärter Abweichung, sonst Map<string, string>.
//
// `verify` liest jede Datei vollständig. loadTools (App-Start, run-python)
// merkt sich die Hashes in .local/tools-cache-node.json und liest ein Werkzeug
// nur dann erneut, wenn sich Pfad, Größe, Änderungszeit, Erstellzeit oder
// Datei-ID geändert haben: die fünf Werkzeuge sind zusammen rund 800 MB groß,
// und sie bei jedem Start im Hauptprozess zu lesen, kostete viele Sekunden.

import {createHash} from 'node:crypto';
import {closeSync, existsSync, mkdirSync, openSync, readFileSync, readSync, renameSync, rmSync,
  statSync, realpathSync, writeFileSync} from 'node:fs';
import {isAbsolute, join, resolve, extname, dirname} from 'node:path';
import {spawn} from 'node:child_process';
import {fileURLToPath} from 'node:url';

const TOOL_KEYS = ['python', 'node', 'ffmpeg', 'ffprobe', 'electron'];
const SHA256_RE = /^[0-9a-f]{64}$/;
const CONFIG_SCHEMA_VERSION = 1;

export class ToolError extends Error {
  constructor(code, detail) {
    super(detail ? `${code}: ${detail}` : code);
    this.name = 'ToolError';
    this.code = code;
  }
}

function sha256FileSync(path) {
  // Blockweise: ein Werkzeug ist bis zu 250 MB groß und soll nicht als Ganzes
  // im Speicher liegen.
  const hash = createHash('sha256');
  const buf = Buffer.allocUnsafe(4 * 1024 * 1024);
  const fd = openSync(path, 'r');
  try {
    for (;;) {
      const n = readSync(fd, buf, 0, buf.length, null);
      if (n === 0) break;
      hash.update(n === buf.length ? buf : buf.subarray(0, n));
    }
  } finally {
    closeSync(fd);
  }
  return hash.digest('hex');
}

const CACHE_NAME = 'tools-cache-node.json';
const CACHE_VERSION = 1;

// Woran ein unverändertes Werkzeug erkannt wird.
function fileIdentity(path) {
  const st = statSync(path, {bigint: true});
  return [st.dev, st.ino, st.size, st.mtimeNs, st.birthtimeNs].map(String);
}

function readHashCache(cachePath) {
  try {
    const doc = JSON.parse(readFileSync(cachePath, 'utf8'));
    if (doc === null || typeof doc !== 'object' || doc.version !== CACHE_VERSION) return {};
    const tools = doc.tools;
    return tools !== null && typeof tools === 'object' && !Array.isArray(tools) ? tools : {};
  } catch {
    return {};
  }
}

function cachedHash(entries, real, identity) {
  const hit = entries[real];
  if (hit === null || typeof hit !== 'object') return null;
  if (!Array.isArray(hit.identity) || hit.identity.length !== identity.length) return null;
  if (!hit.identity.every((v, i) => v === identity[i])) return null;
  return typeof hit.sha256 === 'string' && SHA256_RE.test(hit.sha256) ? hit.sha256 : null;
}

// Der Cache ist eine Abkürzung; ein Schreibfehler ändert am Ergebnis nichts.
function writeHashCache(cachePath, entries) {
  const tmp = `${cachePath}.${process.pid}.tmp`;
  try {
    mkdirSync(dirname(cachePath), {recursive: true});
    writeFileSync(tmp, JSON.stringify({version: CACHE_VERSION, tools: entries}, null, 1));
    renameSync(tmp, cachePath);
  } catch {
    try { rmSync(tmp, {force: true}); } catch { /* ignore */ }
  }
}

function loadConfig(configPath) {
  if (!existsSync(configPath)) {
    throw new ToolError('CONFIG_NOT_FOUND', configPath);
  }
  let raw;
  try {
    raw = readFileSync(configPath, 'utf8');
  } catch (exc) {
    throw new ToolError('CONFIG_UNREADABLE', exc.code || exc.name);
  }
  let data;
  try {
    data = JSON.parse(raw);
  } catch {
    throw new ToolError('CONFIG_INVALID_JSON');
  }
  if (data === null || typeof data !== 'object' || Array.isArray(data)) {
    throw new ToolError('CONFIG_NOT_OBJECT');
  }
  if (data.schema_version !== undefined && data.schema_version !== CONFIG_SCHEMA_VERSION) {
    throw new ToolError('CONFIG_SCHEMA_VERSION_MISMATCH');
  }
  if (data.tools === null || typeof data.tools !== 'object' || Array.isArray(data.tools)) {
    throw new ToolError('CONFIG_TOOLS_MISSING');
  }
  return data;
}

function validateToolPath(key, value) {
  if (typeof value !== 'string' || value.length === 0) {
    throw new ToolError(`PATH_MISSING:${key}`);
  }
  if (!isAbsolute(value)) {
    throw new ToolError(`PATH_NOT_ABSOLUTE:${key}`);
  }
  if (!existsSync(value)) {
    throw new ToolError(`PATH_NOT_FOUND:${key}`);
  }
  const real = realpathSync(value);
  if (real !== value) {
    // Abweichender Realpfad -> Symlink/Junction/Reparse; in P0a ablehnen.
    throw new ToolError(`SYMLINK_OR_REPARSE_NOT_SUPPORTED:${key}`);
  }
  const st = statSync(real);
  if (!st.isFile()) {
    throw new ToolError(`EXECUTABLE_REQUIRED:${key}`);
  }
  if (process.platform === 'win32') {
    if (extname(real).toLowerCase() !== '.exe') {
      throw new ToolError(`EXE_REQUIRED_ON_WINDOWS:${key}`);
    }
  }
  return real;
}

export function verifyTools(root, {useCache = false} = {}) {
  if (typeof root !== 'string' || !isAbsolute(root)) {
    throw new ToolError('ROOT_NOT_ABSOLUTE');
  }
  const cfgPath = join(root, '.local', 'tools.json');
  const cfg = loadConfig(cfgPath);
  const result = new Map();
  const problems = [];
  const cachePath = join(root, '.local', CACHE_NAME);
  const known = useCache ? readHashCache(cachePath) : {};
  const fresh = {};
  let changed = false;
  for (const key of TOOL_KEYS) {
    const entry = cfg.tools[key];
    if (entry === null || typeof entry !== 'object' || Array.isArray(entry)) {
      problems.push(`CONFIG_TOOL_MISSING:${key}`);
      continue;
    }
    if (typeof entry.path !== 'string' || entry.path.length === 0) {
      problems.push(`PATH_MISSING:${key}`);
      continue;
    }
    if (typeof entry.sha256 !== 'string' || !SHA256_RE.test(entry.sha256)) {
      problems.push(`SHA256_INVALID:${key}`);
      continue;
    }
    let real;
    try {
      real = validateToolPath(key, entry.path);
    } catch (exc) {
      problems.push(exc.code ? `${exc.code}:${key}` : `PATH_INVALID:${key}`);
      continue;
    }
    let actual = null;
    let identity = null;
    if (useCache) {
      identity = fileIdentity(real);
      actual = cachedHash(known, real, identity);
    }
    if (actual === null) {
      actual = sha256FileSync(real);
      // Nur merken, wenn sich die Datei während des Lesens nicht geändert hat.
      if (useCache && fileIdentity(real).every((v, i) => v === identity[i])) changed = true;
      else identity = null;
    }
    if (identity !== null) fresh[real] = {identity, sha256: actual};
    if (actual !== entry.sha256) {
      problems.push(`SHA256_MISMATCH:${key}`);
      continue;
    }
    result.set(key, real);
  }
  if (useCache && (changed || Object.keys(fresh).length !== Object.keys(known).length)) {
    writeHashCache(cachePath, fresh);
  }
  if (problems.length > 0) {
    throw new ToolError('TOOL_VERIFY_FAILED', problems.join(','));
  }
  return result;
}

export function loadTools(root) {
  return verifyTools(root, {useCache: true});
}

function runPinned(toolPath, argv, cwd) {
  const child = spawn(toolPath, argv, {
    cwd,
    stdio: 'inherit',
    shell: false,
    windowsHide: true,
  });
  const forward = (sig) => {
    try { child.kill(sig); } catch { /* ignore */ }
  };
  process.once('SIGINT', () => forward('SIGINT'));
  process.once('SIGTERM', () => forward('SIGTERM'));
  child.once('error', (exc) => {
    process.stderr.write(`SPAWN_FAILED: ${exc.code || exc.name}\n`);
    process.exitCode = 4;
  });
  child.once('exit', (code, signal) => {
    if (signal) {
      process.stdout.write(`TOOL_EXIT_SIGNAL ${signal}\n`);
      process.exitCode = 130;
      return;
    }
    process.exitCode = typeof code === 'number' ? code : 4;
  });
}

function splitArgs(list) {
  const idx = list.indexOf('--');
  if (idx === -1) return {head: list, argv: []};
  return {head: list.slice(0, idx), argv: list.slice(idx + 1)};
}

function main(argv) {
  const here = dirname(fileURLToPath(import.meta.url));
  const root = resolve(here, '..');
  const [command, ...rest] = argv;
  if (!command) {
    process.stderr.write('usage: local-tools.mjs <verify|show|run-python|run-electron> [-- args...]\n');
    return 3;
  }
  try {
    if (command === 'verify') {
      const map = verifyTools(root);
      const summary = Object.fromEntries([...map.entries()].map(([k, v]) => [k, v]));
      process.stdout.write(JSON.stringify({verified: true, tools: Object.keys(summary)}, null, 2) + '\n');
      return 0;
    }
    if (command === 'show') {
      const map = verifyTools(root);
      const out = {};
      for (const [k, v] of map.entries()) out[k] = v;
      process.stdout.write(JSON.stringify(out, null, 2) + '\n');
      return 0;
    }
    if (command === 'run-python' || command === 'run-electron') {
      const {head, argv: args} = splitArgs(rest);
      if (head.length !== 0) {
        process.stderr.write(`${command}: unexpected arguments before --\n`);
        return 3;
      }
      const map = loadTools(root);
      const key = command === 'run-python' ? 'python' : 'electron';
      const exe = map.get(key);
      if (!exe) {
        process.stderr.write(`MISSING_TOOL:${key}\n`);
        return 2;
      }
      runPinned(exe, args, root);
      return null; // Exit über Kindprozess
    }
    process.stderr.write(`unknown command: ${command}\n`);
    return 3;
  } catch (exc) {
    if (exc instanceof ToolError) {
      process.stderr.write(`TOOL_ERROR: ${exc.message}\n`);
      return exc.code === 'TOOL_VERIFY_FAILED' || exc.code?.startsWith?.('SHA256') || exc.code?.startsWith?.('PATH_') ? 2 : 3;
    }
    process.stderr.write(`INTERNAL_ERROR: ${exc?.name || 'Error'}\n`);
    return 4;
  }
}

const invokedDirectly = (() => {
  try {
    return realpathSync(process.argv[1] || '') === fileURLToPath(import.meta.url);
  } catch {
    return false;
  }
})();

if (invokedDirectly) {
  const rc = main(process.argv.slice(2));
  if (rc !== null) process.exitCode = rc;
}
