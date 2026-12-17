import {test, mock} from 'node:test';
import assert from 'node:assert/strict';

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
  namedExports: {loadTools: () => {throw 'boom';}},
});
await import('../main/index.mjs');

test('startup maps an uncoded failure to STARTUP_FAILED', async () => {
  assert.equal(await exited, 1);
});
