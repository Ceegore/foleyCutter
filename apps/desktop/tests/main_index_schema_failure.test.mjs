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
  namedExports: {loadTools: () => new Map([['python', 'C:\\fake\\python.exe']])},
});
mock.module('ajv/dist/2020.js', {
  defaultExport: class {
    addFormat() {}
    compile() {throw new Error('bad\nschema');}
  },
});

await import('../main/index.mjs');

test('schema compile failure fails startup', async () => {
  assert.equal(await exited, 1);
});
