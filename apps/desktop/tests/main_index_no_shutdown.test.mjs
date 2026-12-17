import {test, mock} from 'node:test';
import assert from 'node:assert/strict';
import * as realFs from 'node:fs';

let exitResolve;
const exited = new Promise((resolve) => {exitResolve = resolve;});
const app = {on() {}, async whenReady() {}, exit(code) {exitResolve(code);}};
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
mock.module('../../../scripts/local-tools.mjs', {
  namedExports: {loadTools: () => new Map([['python', 'python']])},
});
mock.module('node:fs', {
  namedExports: {
    ...realFs,
    readFileSync(path, ...rest) {
      if (String(path).endsWith('rpc.json')) {
        return JSON.stringify({hello: {params: {type: 'object'}, result: {type: 'object'}}});
      }
      return realFs.readFileSync(path, ...rest);
    },
  },
});
await import('../main/index.mjs');

test('startup rejects a contract without shutdown', async () => {
  assert.equal(await exited, 1);
});
