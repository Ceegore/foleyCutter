import {test, mock} from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp, writeFile, rm, realpath} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';

const app = {
  on() {},
  whenReady() {return new Promise(() => {});},
  exit() {},
};
mock.module('electron', {
  namedExports: {
    app,
    BrowserWindow: class {},
    dialog: {},
    ipcMain: {removeHandler() {}},
    protocol: {registerSchemesAsPrivileged() {}},
    session: {},
  },
});
mock.module('../../../scripts/local-tools.mjs', {namedExports: {loadTools: () => new Map()}});
const main = await import('../main/index.mjs');

const tempDir = async () => realpath(await mkdtemp(join(tmpdir(), 'foley-main-helpers-')));
const writeJson = (path, value) => writeFile(path, JSON.stringify(value));

test('cloneNode handles arrays/objects and strips id', () => {
  assert.deepEqual(main.cloneNode([{$id: 'x', a: 1}, 2]), [{a: 1}, 2]);
  assert.deepEqual(main.cloneNode({$id: 'x', nested: {$id: 'y', v: true}}),
    {nested: {v: true}});
  assert.equal(main.cloneNode(null), null);
  assert.equal(main.cloneNode('x'), 'x');
});

test('shared candidate loader rejects malformed JSON/object', async () => {
  const root = await tempDir();
  try {
    const badJson = join(root, 'bad.json');
    await writeFile(badJson, '{');
    assert.throws(() => main.loadSharedCandidate(badJson), /CONTRACT_INVALID_JSON/);
    const notObject = join(root, 'array.json');
    await writeFile(notObject, '[]');
    assert.throws(() => main.loadSharedCandidate(notObject), /CONTRACT_INVALID_JSON/);
    const ok = join(root, 'ok.json');
    await writeJson(ok, {$id: 'x', properties: {}});
    assert.deepEqual(main.loadSharedCandidate(ok), {$id: 'x', properties: {}});
  } finally {
    await rm(root, {recursive: true, force: true});
  }
});

test('inlineCandidateRefs walks arrays/objects and strips nested ids', () => {
  const shared = {
    $id: 'root',
    properties: {
      candidate: {$ref: 'foley.candidate.dto', $id: 'inner'},
      candidateExtra: {$ref: 'foley.candidate.dto', extra: true},
      other: {$ref: 'other', extra: true},
      array: [{$ref: '#/$defs/foley.candidate.dto'}, {$id: 'nested'}],
    },
  };
  const doc = {
    method: {
      params: {
        type: 'object',
        properties: {
          candidate: {$ref: 'foley.candidate.dto'},
          extraCandidate: {$ref: 'foley.candidate.dto', extra: true},
          nested: {$id: 'x', type: 'string'},
        },
      },
      result: null,
      other: 1,
    },
    bad: null,
  };
  main.inlineCandidateRefs(doc, shared);
  assert.equal(doc.method.result, null);
  assert.equal(doc.method.params.properties.candidate.$id, undefined);
  assert.equal(doc.method.params.properties.candidate.$schema,
    'https://json-schema.org/draft/2020-12/schema');
  assert.equal(doc.method.params.properties.nested.$id, undefined);
});

test('loadContract validates JSON, object shape, extra files and methods', async () => {
  const root = await tempDir();
  try {
    const contract = join(root, 'rpc.json');
    const good = {hello: {params: {type: 'object'}, result: {type: 'object'}}};
    await writeFile(contract, '{');
    assert.throws(() => main.loadContract(contract), /CONTRACT_INVALID_JSON/);
    await writeFile(contract, '[]');
    assert.throws(() => main.loadContract(contract), /CONTRACT_NOT_OBJECT/);
    await writeFile(contract, '{}');
    assert.throws(() => main.loadContract(contract), /CONTRACT_EMPTY/);
    await writeFile(contract, JSON.stringify({hello: {}}));
    assert.throws(() => main.loadContract(contract), /CONTRACT_BAD_METHOD/);
    await writeJson(contract, good);
    assert.deepEqual(main.loadContract(contract).methods, ['hello']);
    const batch = join(root, 'batch.json');
    await writeFile(batch, '[]');
    assert.throws(() => main.loadContract(contract), /CONTRACT_NOT_OBJECT/);
    await writeFile(batch, '{');
    assert.throws(() => main.loadContract(contract), /CONTRACT_INVALID_JSON/);
    await writeJson(batch, good);
    assert.throws(() => main.loadContract(contract), /CONTRACT_DUPLICATE_METHOD/);
    await writeJson(batch, {extra: {params: {type: 'object'}, result: {type: 'object'}}});
    assert.deepEqual(main.loadContract(contract).methods, ['extra', 'hello']);
  } finally {
    await rm(root, {recursive: true, force: true});
  }
});

test('buildValidators checks params/results and reports schema errors', () => {
  const {check} = main.buildValidators({
    demo: {
      params: {type: 'object', required: ['x'], properties: {x: {type: 'integer'}}},
      result: {type: 'object', required: ['ok'], properties: {ok: {type: 'boolean'}}},
    },
  });
  assert.equal(check('demo.params', {x: 1}, 'demo.params'), undefined);
  assert.equal(check('demo.result', {ok: true}, 'demo.result'), undefined);
  assert.throws(() => check('demo.params', {x: 'bad'}, 'demo.params'), (e) =>
    e.code === 'SCHEMA_VIOLATION' && e.validationPath === '/x');
  assert.throws(() => check('demo.result', {}, 'demo.result'), (e) =>
    e.code === 'SCHEMA_VIOLATION');
  assert.throws(() => check('missing', {}, 'missing'), (e) => e.code === 'SCHEMA_VIOLATION');
  assert.throws(() => main.buildValidators({
    broken: {params: {type: 'not-a-type'}, result: {type: 'object'}},
  }), (e) => e.code === 'SCHEMA_COMPILE');
  const throwing = new Proxy({}, {get(_target, key) {
    if (key === 'type') throw 'not-an-error';
    return undefined;
  }});
  assert.throws(() => main.buildValidators({
    broken: {params: throwing, result: {type: 'object'}},
  }), (e) => e.code === 'SCHEMA_COMPILE');
});

test('safeChildEnv copies only string environment values', () => {
  const previous = process.env.QA_UNSAFE_SECRET;
  process.env.QA_UNSAFE_SECRET = 'secret';
  try {
    const env = main.safeChildEnv();
    assert.equal(Object.hasOwn(env, 'QA_UNSAFE_SECRET'), false);
    for (const value of Object.values(env)) assert.equal(typeof value, 'string');
  } finally {
    if (previous === undefined) delete process.env.QA_UNSAFE_SECRET;
    else process.env.QA_UNSAFE_SECRET = previous;
  }
});
