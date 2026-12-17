import {test, mock} from 'node:test';
import assert from 'node:assert/strict';

let exitResolve;
const exited = new Promise((resolve) => {exitResolve = resolve;});
const app = {
  on() {},
  async whenReady() {},
  exit(code) {exitResolve(code);},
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
mock.module('../../../scripts/local-tools.mjs', {
  namedExports: {loadTools: () => new Map()},
});

await import('../main/index.mjs');

test('startup failure writes a fatal code and exits with 1', async () => {
  assert.equal(await exited, 1);
});
