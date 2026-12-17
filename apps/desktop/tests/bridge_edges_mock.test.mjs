import {test, mock} from 'node:test';
import assert from 'node:assert/strict';
import * as realFs from 'node:fs/promises';
import {basename} from 'node:path';

const fakePrefix = 'Z:\\';
const isFake = (path) => typeof path === 'string' && path.startsWith(fakePrefix);
const fakeStat = async (path, ...args) => {
  if (!isFake(path)) return realFs.stat(path, ...args);
  const file = path.includes('file');
  return {size: file ? 10 : 0,
    isFile: () => file, isDirectory: () => !file};
};
mock.module('node:fs/promises', {
  namedExports: {
    ...realFs,
    async realpath(path, ...args) {
      return isFake(path) ? path : realFs.realpath(path, ...args);
    },
    stat: fakeStat,
    async readdir(path, ...args) {
      return isFake(path) ? [] : realFs.readdir(path, ...args);
    },
  },
});
const {createBridge, createProjectTokenStore} = await import('../main/bridge.mjs');

const responses = {};
const bridge = createBridge({
  client: {async call() {return {};}},
  tokens: createProjectTokenStore(),
  compiled: {},
  validateParams() {},
  validateResult() {},
  dialogs: {
    async show(kind) {return {canceled: false, filePaths: responses[kind]};},
  },
  registry: {
    register() {}, handle() {}, revoke() {}, clear() {},
  },
});

test('dialog basenames reject empty/long/colon/control/dot names', async () => {
  const cases = [
    ['create', [`${fakePrefix}`]],
    ['open', [`${fakePrefix}${'a'.repeat(520)}`]],
    ['files', [`${fakePrefix}bad:file.wav`]],
    ['folder', [`${fakePrefix}bad\u0001dir`]],
    ['target', [`${fakePrefix}dir\\.`]],
  ];
  for (const [kind, paths] of cases) {
    responses[kind] = paths;
    assert.equal(basename(paths[0]).length >= 0, true);
    await assert.rejects(() => bridge.dispatch({method: 'os.choose', kind}),
      (e) => e.code === 'DIALOG_NAMES');
  }
});

test('drop rejects unsafe basenames', async () => {
  await assert.rejects(
    () => bridge.dispatch({method: 'os.drop', paths: [`${fakePrefix}bad:file.wav`]}),
    (e) => e.code === 'DROP_INVALID_PATH');
});
