import {test, mock} from 'node:test';
import assert from 'node:assert/strict';
import realFs from 'node:fs';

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
mock.module('node:fs', {
  namedExports: {
    readFileSync(path, ...args) {
      if (String(path).endsWith('batch.json')) {
        const err = new Error('locked');
        err.code = 'EACCES';
        throw err;
      }
      return realFs.readFileSync(path, ...args);
    },
    readdirSync: realFs.readdirSync,
    constants: realFs.constants,
  },
});

await import('../main/index.mjs');

test('unreadable auxiliary contract fails startup', async () => {
  assert.equal(await exited, 1);
});
