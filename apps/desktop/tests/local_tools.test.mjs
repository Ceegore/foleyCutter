// The app start must not read 800 MB of tools every time, and the shortcut
// must never make a changed tool look unchanged.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, utimesSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {loadTools, verifyTools, ToolError} from '../../../scripts/local-tools.mjs';

const KEYS = ['python', 'node', 'ffmpeg', 'ffprobe', 'electron'];
const sha = (data) => createHash('sha256').update(data).digest('hex');

function project(t) {
  const root = realpathSync(mkdtempSync(join(tmpdir(), 'foley-tools-')));
  t.after(() => rmSync(root, {recursive: true, force: true}));
  mkdirSync(join(root, '.local'));
  mkdirSync(join(root, 'bin'));
  const tools = {};
  for (const key of KEYS) {
    const path = join(root, 'bin', `${key}.exe`);
    writeFileSync(path, `program ${key}`);
    tools[key] = {path, sha256: sha(`program ${key}`)};
  }
  writeFileSync(join(root, '.local', 'tools.json'), JSON.stringify({schema_version: 1, tools}));
  return {root, tools, cache: join(root, '.local', 'tools-cache-node.json')};
}

const failure = (fn) => {
  try { fn(); } catch (e) { assert.ok(e instanceof ToolError); return e.message; }
  assert.fail('expected a ToolError');
  return '';
};

test('loadTools remembers the hashes of unchanged tools', (t) => {
  const {root, tools, cache} = project(t);
  const first = loadTools(root);
  assert.deepEqual([...first.keys()], KEYS);
  const stored = JSON.parse(readFileSync(cache, 'utf8'));
  assert.equal(stored.version, 1);
  assert.deepEqual(Object.keys(stored.tools).sort(), KEYS.map((k) => tools[k].path).sort());
  for (const key of KEYS) {
    const entry = stored.tools[tools[key].path];
    assert.equal(entry.sha256, tools[key].sha256);
    assert.equal(entry.identity.length, 5);
  }
  // The stored hash is what the second call uses: replace one by a wrong value
  // for the same, unchanged file and the pin no longer matches.
  stored.tools[tools.ffmpeg.path].sha256 = 'f'.repeat(64);
  writeFileSync(cache, JSON.stringify(stored));
  assert.match(failure(() => loadTools(root)), /SHA256_MISMATCH:ffmpeg/);
  // The explicit verification reads the files and is not misled by the cache.
  assert.equal(verifyTools(root).size, 5);
});

test('a changed tool is read again and reported', (t) => {
  const {root, tools} = project(t);
  loadTools(root);
  writeFileSync(tools.ffprobe.path, 'something else entirely');
  assert.match(failure(() => loadTools(root)), /SHA256_MISMATCH:ffprobe/);
  // Still reported on the next start: the wrong hash is cached for the new file.
  assert.match(failure(() => loadTools(root)), /SHA256_MISMATCH:ffprobe/);
  writeFileSync(tools.ffprobe.path, 'program ffprobe');
  assert.equal(loadTools(root).size, 5);
});

test('same size and content length but a new timestamp is read again', (t) => {
  const {root, tools} = project(t);
  loadTools(root);
  writeFileSync(tools.node.path, 'PROGRAM NODE');
  const later = new Date(Date.now() + 5000);
  utimesSync(tools.node.path, later, later);
  assert.match(failure(() => loadTools(root)), /SHA256_MISMATCH:node/);
});

for (const damage of ['not json', '[]', '{"version":7,"tools":{}}', '{"version":1,"tools":[]}', '{"version":1}']) {
  test(`a damaged cache is ignored and rewritten: ${damage}`, (t) => {
    const {root, cache} = project(t);
    writeFileSync(cache, damage);
    assert.equal(loadTools(root).size, 5);
    assert.equal(Object.keys(JSON.parse(readFileSync(cache, 'utf8')).tools).length, 5);
  });
}

test('entries of the wrong shape are not trusted', (t) => {
  const {root, tools, cache} = project(t);
  loadTools(root);
  const stored = JSON.parse(readFileSync(cache, 'utf8'));
  const good = stored.tools[tools.python.path];
  for (const entry of [
    {identity: good.identity.slice(0, 4), sha256: 'f'.repeat(64)},
    {identity: [...good.identity.slice(0, 4), '1'], sha256: 'f'.repeat(64)},
    {identity: good.identity, sha256: 'F'.repeat(64)},
    {identity: good.identity},
    'text', null,
  ]) {
    stored.tools[tools.python.path] = entry;
    writeFileSync(cache, JSON.stringify(stored));
    assert.equal(loadTools(root).size, 5, JSON.stringify(entry));
  }
});

test('verifyTools without the option writes no cache', (t) => {
  const {root, cache} = project(t);
  assert.equal(verifyTools(root).size, 5);
  assert.throws(() => readFileSync(cache), {code: 'ENOENT'});
});
